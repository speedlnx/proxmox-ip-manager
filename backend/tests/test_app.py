import os
import shutil
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

_TEST_BACKUPS_DIR = tempfile.mkdtemp(prefix="pve_router_backups_")
os.environ["DATABASE_URL"] = "sqlite:///./test_proxmox_manager.db"
os.environ["ROUTER_MONITOR_ENABLED"] = "false"
os.environ["ROUTER_BACKUPS_DIR"] = _TEST_BACKUPS_DIR

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app, seed_defaults
from app.services.fattureincloud_service import FicClientInfo
from app.services.ispconfig_service import IspConfigSnapshot
from app.services.mikrotik_service import MikrotikAssignmentResult
from app.services.proxmox_service import ProxmoxVmInfo
from app.services.router_config_service import MikrotikConfigSnapshot, hash_config_text, normalize_mikrotik_sections


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed_defaults()
    yield
    Base.metadata.drop_all(bind=engine)
    if os.path.isdir(_TEST_BACKUPS_DIR):
        shutil.rmtree(_TEST_BACKUPS_DIR, ignore_errors=True)
        os.makedirs(_TEST_BACKUPS_DIR, exist_ok=True)


def test_full_lifecycle_proxmox_fic_ip_mikrotik_archive():
    with TestClient(app) as client:
        # 1. Create a public IP subnet (/29 -> 6 usable IPs)
        res = client.post(
            "/api/subnets",
            json={
                "name": "Classe Test /29",
                "cidr": "203.0.113.0/29",
                "gateway": "203.0.113.1",
                "mikrotik_interface": "ether1-wan",
                "exclude_network_broadcast": True,
            },
        )
        assert res.status_code == 201, res.text
        subnet = res.json()
        assert subnet["network"] == "203.0.113.0"
        assert subnet["prefix_length"] == 29
        assert subnet["total_ips"] == 6
        assert subnet["reserved_ips"] == 1  # gateway 203.0.113.1
        assert subnet["available_ips"] == 5

        avail = client.get("/api/ips/available").json()
        assert len(avail) == 5
        first_free_ip = avail[0]
        assert first_free_ip["ip_address"] == "203.0.113.2"

        # 2. Sync clients from Fatture in Cloud (mocked)
        with patch(
            "app.routers.clients.FattureInCloudClient.list_clients",
            new=AsyncMock(
                return_value=[
                    FicClientInfo(
                        fic_id=501,
                        name="Acme Srl",
                        vat_number="IT01234567890",
                        email="info@acme.it",
                        city="Milano",
                    )
                ]
            ),
        ):
            c_sync = client.post("/api/clients/sync")
            assert c_sync.status_code == 200
            assert c_sync.json()["imported"] == 1

        clients_list = client.get("/api/clients").json()
        assert len(clients_list) == 1
        acme_id = clients_list[0]["id"]

        # 3. Sync VMs/LXCs from Proxmox (mocked)
        pve_vms = [
            ProxmoxVmInfo(
                vmid=101,
                node="pve1",
                vm_type="qemu",
                name="web-acme",
                status="running",
                cpu_cores=4,
                memory_mb=4096,
                disk_gb=80.0,
                private_ip="10.10.20.101",
            ),
            ProxmoxVmInfo(
                vmid=102,
                node="pve1",
                vm_type="lxc",
                name="mail-internal",
                status="running",
                cpu_cores=2,
                memory_mb=2048,
                disk_gb=40.0,
                private_ip=None,  # Proxmox didn't return IP
            ),
        ]
        with patch(
            "app.routers.vms.ProxmoxClient.list_vms_and_containers",
            new=AsyncMock(return_value=pve_vms),
        ):
            v_sync = client.post("/api/vms/sync")
            assert v_sync.status_code == 200
            assert v_sync.json()["imported"] == 2

        vms = client.get("/api/vms?archived=false").json()
        assert len(vms) == 2
        vm101 = next(v for v in vms if v["proxmox_vmid"] == 101)
        vm102 = next(v for v in vms if v["proxmox_vmid"] == 102)
        assert vm101["private_ip"] == "10.10.20.101"
        assert vm102["private_ip"] is None

        # 4. Update VM 101 (client + service type) and VM 102 (manual private IP + direct)
        u1 = client.patch(
            f"/api/vms/{vm101['id']}",
            json={
                "ownership_type": "client",
                "client_id": acme_id,
                "service_type": "Server web e mail",
            },
        )
        assert u1.status_code == 200
        assert u1.json()["client_name"] == "Acme Srl"
        assert u1.json()["service_type"] == "Server web e mail"

        u2 = client.patch(
            f"/api/vms/{vm102['id']}",
            json={
                "ownership_type": "direct",
                "service_type": "Mailserver",
                "private_ip": "10.10.20.102",
            },
        )
        assert u2.status_code == 200
        assert u2.json()["private_ip"] == "10.10.20.102"

        # 5. Assign public IP to VM 101 and verify MikroTik call
        mock_cfg = MagicMock(
            return_value=MikrotikAssignmentResult(
                address_id="*A1", dstnat_id="*N1", srcnat_id="*N2"
            )
        )
        with patch("app.routers.vms.MikrotikClient.configure_public_ip", mock_cfg):
            a_res = client.post(
                f"/api/vms/{vm101['id']}/assign-ip",
                json={"public_ip_id": first_free_ip["id"], "apply_mikrotik": True},
            )
            assert a_res.status_code == 200, a_res.text
            assert a_res.json()["public_ip_address"] == "203.0.113.2"
            assert a_res.json()["mikrotik_synced"] is True
            mock_cfg.assert_called_once_with(
                public_ip="203.0.113.2",
                prefix_length=29,
                network="203.0.113.0",
                interface="ether1-wan",
                private_ip="10.10.20.101",
                vm_name="web-acme",
                vmid=101,
                address_mode="standard",
                manual_network=None,
            )

        assert len(client.get("/api/ips/available").json()) == 4

        # 6. Simulate VM 101 deleted on Proxmox -> sync archives it and releases IP + removes MikroTik rules
        mock_rm = MagicMock()
        with (
            patch(
                "app.routers.vms.ProxmoxClient.list_vms_and_containers",
                new=AsyncMock(return_value=[pve_vms[1]]),
            ),
            patch("app.routers.vms.MikrotikClient.remove_public_ip", mock_rm),
        ):
            sync2 = client.post("/api/vms/sync")
            assert sync2.status_code == 200
            assert sync2.json()["archived"] == 1
            assert sync2.json()["released_ips"] == 1
            mock_rm.assert_called_once()

        # Verify IP is back to available and VM 101 is in archive with historical IP
        assert len(client.get("/api/ips/available").json()) == 5
        archived = client.get("/api/vms?archived=true").json()
        assert len(archived) == 1
        assert archived[0]["name"] == "web-acme"
        assert archived[0]["archived_public_ip"] == "203.0.113.2"
        assert archived[0]["client_name"] == "Acme Srl"


def test_fic_client_strips_bearer_and_diagnoses_vat_as_company_id():
    import httpx
    from app.schemas.schemas import IntegrationSettingsOut
    from app.services.fattureincloud_service import FattureInCloudClient

    cfg = IntegrationSettingsOut(
        fic_access_token="Bearer a/test-token-123",
        fic_company_id="01622310702",
    )
    fic = FattureInCloudClient(cfg)
    assert fic.access_token == "a/test-token-123"

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.get = AsyncMock(
        side_effect=[
            httpx.Response(401, json={"error": {"message": "Unauthorized"}}),
            httpx.Response(
                200,
                json={
                    "data": {
                        "companies": [
                            {"id": 19684, "name": "Test Srl", "vat_number": "01622310702"}
                        ]
                    }
                },
            ),
        ]
    )

    with patch("app.services.fattureincloud_service.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(ValueError) as exc_info:
            import asyncio

            asyncio.run(fic.test_connection())
        assert "Partita IVA" in str(exc_info.value)
        assert "19684" in str(exc_info.value)


def test_fic_companies_endpoint():
    with TestClient(app) as client:
        with patch(
            "app.routers.settings.FattureInCloudClient.list_companies",
            new=AsyncMock(return_value=[{"id": 19684, "name": "Test Srl", "vat_number": "01622310702"}]),
        ):
            res = client.post("/api/settings/fic-companies", json={"fic_access_token": "a/tok"})
            assert res.status_code == 200
            assert res.json()["companies"] == [
                {"id": 19684, "name": "Test Srl", "vat_number": "01622310702", "tax_code": None}
            ]


def test_backup_export_and_restore():
    with TestClient(app) as client:
        # Seed a subnet, client, service type, and settings
        s_res = client.post(
            "/api/subnets",
            json={
                "name": "Backup Net",
                "cidr": "198.51.100.0/29",
                "gateway": "198.51.100.1",
                "mikrotik_interface": "ether1",
                "exclude_network_broadcast": True,
            },
        )
        assert s_res.status_code == 201
        client.post("/api/service-types", json={"name": "Custom Backup Service"})
        client.put(
            "/api/settings",
            json={
                "proxmox_host": "pve.example.local",
                "mikrotik_host": "mk.example.local",
                "mikrotik_port": 8729,
                "mikrotik_use_ssl": True,
                "mikrotik_verify_ssl": False,
            },
        )

        # Export full backup
        exp = client.get("/api/backup/export")
        assert exp.status_code == 200
        backup = exp.json()
        assert backup["version"] == 1
        assert len(backup["data"]["ip_subnets"]) == 1
        assert len(backup["data"]["public_ips"]) == 6
        assert any(st["name"] == "Custom Backup Service" for st in backup["data"]["service_types"])

        # Mutate state (delete subnet)
        subnet_id = backup["data"]["ip_subnets"][0]["id"]
        assert client.delete(f"/api/subnets/{subnet_id}").status_code == 204
        assert client.get("/api/subnets").json() == []

        # Restore backup
        rst = client.post("/api/backup/restore", json=backup)
        assert rst.status_code == 200
        assert rst.json()["ok"] is True
        assert rst.json()["restored"]["ip_subnets"] == 1
        assert rst.json()["restored"]["public_ips"] == 6

        # Verify restored data
        subnets = client.get("/api/subnets").json()
        assert len(subnets) == 1
        assert subnets[0]["cidr"] == "198.51.100.0/29"
        cfg = client.get("/api/settings").json()
        assert cfg["mikrotik_use_ssl"] is True
        assert cfg["mikrotik_verify_ssl"] is False
        assert cfg["mikrotik_port"] == 8729


def test_mikrotik_ssl_self_signed_context():
    import ssl
    from app.schemas.schemas import IntegrationSettingsOut
    from app.services.mikrotik_service import MikrotikClient

    cfg = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_port=8729,
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_ssl=True,
        mikrotik_verify_ssl=False,
    )
    mk = MikrotikClient(cfg)
    with patch("app.services.mikrotik_service.routeros_api.RouterOsApiPool") as mock_pool:
        mk._create_pool()
        mock_pool.assert_called_once()
        kwargs = mock_pool.call_args.kwargs
        assert kwargs["use_ssl"] is True
        assert kwargs["ssl_verify"] is False
        assert kwargs["ssl_verify_hostname"] is False
        ctx = kwargs["ssl_context"]
        assert ctx is not None
        assert ctx.check_hostname is False
        assert ctx.verify_mode == ssl.CERT_NONE


def test_cloudflare_sync_change_ip_and_rollback():
    from app.services.cloudflare_service import CfDnsRecordInfo

    with TestClient(app) as client:
        # 1. Create subnet, sync 1 VM, assign first IP
        s_res = client.post(
            "/api/subnets",
            json={
                "name": "CF Test /29",
                "cidr": "203.0.113.0/29",
                "gateway": "203.0.113.1",
                "mikrotik_interface": "ether1",
                "exclude_network_broadcast": True,
            },
        )
        assert s_res.status_code == 201
        avail = client.get("/api/ips/available").json()
        ip1, ip2 = avail[0], avail[1]

        with patch(
            "app.routers.vms.ProxmoxClient.list_vms_and_containers",
            new=AsyncMock(
                return_value=[
                    ProxmoxVmInfo(
                        vmid=201,
                        node="pve1",
                        vm_type="qemu",
                        name="web-cf",
                        status="running",
                        private_ip="10.0.0.10",
                    )
                ]
            ),
        ):
            assert client.post("/api/vms/sync").status_code == 200

        vm_id = client.get("/api/vms?archived=false").json()[0]["id"]
        assert (
            client.post(
                f"/api/vms/{vm_id}/assign-ip",
                json={"public_ip_id": ip1["id"], "apply_mikrotik": False},
            ).status_code
            == 200
        )

        # 2. Sync Cloudflare records (mocked)
        client.put("/api/settings", json={"cloudflare_api_token": "cf-test-token"})
        with patch(
            "app.routers.cloudflare.CloudflareClient.list_all_a_records",
            new=AsyncMock(
                return_value=(
                    1,
                    [
                        CfDnsRecordInfo(
                            zone_id="z1",
                            zone_name="example.it",
                            record_id="r1",
                            record_name="app.example.it",
                            record_type="A",
                            content=ip1["ip_address"],
                            proxied=True,
                            ttl=1,
                        )
                    ],
                )
            ),
        ):
            sync_res = client.post("/api/cloudflare/sync")
            assert sync_res.status_code == 200
            assert sync_res.json()["matched_public_ips"] == 1

        # Verify subnet IP includes matching cloudflare_records
        subnets = client.get("/api/subnets").json()
        matched_ip_row = next(x for x in subnets[0]["ips"] if x["ip_address"] == ip1["ip_address"])
        assert len(matched_ip_row["cloudflare_records"]) == 1
        assert matched_ip_row["cloudflare_records"][0]["record_name"] == "app.example.it"

        # 3. Change IP + update Cloudflare DNS
        with patch(
            "app.routers.vms.CloudflareClient.update_dns_record_content",
            new=AsyncMock(return_value={"id": "r1", "content": ip2["ip_address"]}),
        ) as mock_patch:
            chg_res = client.post(
                f"/api/vms/{vm_id}/change-ip",
                json={
                    "new_public_ip_id": ip2["id"],
                    "apply_mikrotik": False,
                    "update_cloudflare": True,
                    "cloudflare_record_ids": ["r1"],
                },
            )
            assert chg_res.status_code == 200
            body = chg_res.json()
            assert body["vm"]["public_ip_address"] == ip2["ip_address"]
            assert body["dns_batch"]["status"] == "applied"
            assert body["dns_batch"]["items"][0]["new_content"] == ip2["ip_address"]
            mock_patch.assert_awaited_once_with("z1", "r1", ip2["ip_address"])

        # 4. Rollback DNS batch
        batch_id = body["dns_batch"]["id"]
        with patch(
            "app.routers.cloudflare.CloudflareClient.update_dns_record_content",
            new=AsyncMock(return_value={"id": "r1", "content": ip1["ip_address"]}),
        ) as mock_rb:
            rb_res = client.post(f"/api/cloudflare/batches/{batch_id}/rollback")
            assert rb_res.status_code == 200
            rb = rb_res.json()
            assert rb["status"] == "rolled_back"
            assert rb["items"][0]["status"] == "rolled_back"
            mock_rb.assert_awaited_once_with("z1", "r1", ip1["ip_address"])

        # Verify local cache reverted back to ip1
        recs = client.get(f"/api/cloudflare/records?ip={ip1['ip_address']}").json()
        assert len(recs) == 1
        assert recs[0]["record_name"] == "app.example.it"


def test_mikrotik_manual_network_mode_without_netmask():
    from app.schemas.schemas import IntegrationSettingsOut
    from app.services.mikrotik_service import MikrotikClient

    cfg = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_rest=True,
        mikrotik_rest_url="https://192.168.88.1/rest",
    )
    mk = MikrotikClient(cfg)
    with patch.object(mk, "_configure_via_rest", return_value=MikrotikAssignmentResult("1", "2", "3")) as mock_rest:
        mk.configure_public_ip(
            public_ip="203.0.113.2",
            prefix_length=29,
            network="203.0.113.0",
            interface="ether1",
            private_ip="10.0.0.10",
            vm_name="vm-manual",
            vmid=301,
            address_mode="manual_network",
            manual_network="198.51.100.1",
        )
        addr_payload = mock_rest.call_args.args[0]
        assert addr_payload["address"] == "203.0.113.2"
        assert addr_payload["network"] == "198.51.100.1"

    with TestClient(app) as client:
        s_res = client.post(
            "/api/subnets",
            json={
                "name": "Manual Net Test",
                "cidr": "203.0.113.0/29",
                "mikrotik_interface": "ether1",
            },
        )
        assert s_res.status_code == 201
        ip1 = client.get("/api/ips/available").json()[0]
        with patch(
            "app.routers.vms.ProxmoxClient.list_vms_and_containers",
            new=AsyncMock(
                return_value=[
                    ProxmoxVmInfo(
                        vmid=301,
                        node="pve1",
                        vm_type="qemu",
                        name="vm-manual",
                        status="running",
                        private_ip="10.0.0.10",
                    )
                ]
            ),
        ):
            assert client.post("/api/vms/sync").status_code == 200
        vm_id = client.get("/api/vms?archived=false").json()[0]["id"]

        bad = client.post(
            f"/api/vms/{vm_id}/assign-ip",
            json={
                "public_ip_id": ip1["id"],
                "apply_mikrotik": True,
                "mikrotik_address_mode": "manual_network",
                "mikrotik_network": "",
            },
        )
        assert bad.status_code == 400

        with patch(
            "app.routers.vms.MikrotikClient.configure_public_ip",
            return_value=MikrotikAssignmentResult("1", "2", "3"),
        ) as mock_cfg:
            ok = client.post(
                f"/api/vms/{vm_id}/assign-ip",
                json={
                    "public_ip_id": ip1["id"],
                    "apply_mikrotik": True,
                    "mikrotik_address_mode": "manual_network",
                    "mikrotik_network": "198.51.100.1",
                },
            )
            assert ok.status_code == 200
            assert mock_cfg.call_args.kwargs["address_mode"] == "manual_network"
            assert mock_cfg.call_args.kwargs["manual_network"] == "198.51.100.1"


def test_mikrotik_nat_rules_placed_before_index_1():
    import httpx
    from app.schemas.schemas import IntegrationSettingsOut
    from app.services.mikrotik_service import MikrotikClient

    # 1. REST API mode
    cfg_rest = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_rest=True,
        mikrotik_rest_url="https://192.168.88.1/rest",
    )
    mk_rest = MikrotikClient(cfg_rest)
    mock_http = MagicMock()
    mock_http.__enter__ = MagicMock(return_value=mock_http)
    mock_http.__exit__ = MagicMock(return_value=None)
    mock_http.get.return_value = httpx.Response(
        200,
        json=[{".id": "*0"}, {".id": "*7"}, {".id": "*9"}],
        request=httpx.Request("GET", "https://192.168.88.1/rest/ip/firewall/nat"),
    )
    mock_http.put.side_effect = [
        httpx.Response(201, json={".id": "*A1"}, request=httpx.Request("PUT", "https://x")),
        httpx.Response(201, json={".id": "*N1"}, request=httpx.Request("PUT", "https://x")),
        httpx.Response(201, json={".id": "*N2"}, request=httpx.Request("PUT", "https://x")),
    ]
    with patch("app.services.mikrotik_service.httpx.Client", return_value=mock_http):
        res = mk_rest.configure_public_ip("203.0.113.2", 29, "203.0.113.0", "ether1", "10.0.0.2", "vm1", 101)
        assert res.dstnat_id == "*N1"
        assert res.srcnat_id == "*N2"
        assert mock_http.put.call_args_list[1].kwargs["json"]["place-before"] == "*7"
        assert mock_http.put.call_args_list[2].kwargs["json"]["place-before"] == "*7"

    # 2. Binary API mode
    cfg_bin = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_rest=False,
    )
    mk_bin = MikrotikClient(cfg_bin)
    mock_addr_res = MagicMock()
    mock_addr_res.add.return_value = [{"ret": "*A2"}]
    mock_nat_res = MagicMock()
    mock_nat_res.get.return_value = [{"id": "*0"}, {"id": "*5"}]
    mock_nat_res.add.side_effect = [[{"ret": "*N3"}], [{"ret": "*N4"}]]
    mock_api = MagicMock()
    mock_api.get_resource.side_effect = lambda path: mock_addr_res if path == "/ip/address" else mock_nat_res
    mock_pool = MagicMock()
    mock_pool.get_api.return_value = mock_api

    with patch.object(mk_bin, "_create_pool", return_value=mock_pool):
        res2 = mk_bin.configure_public_ip("203.0.113.3", 29, "203.0.113.0", "ether1", "10.0.0.3", "vm2", 102)
        assert res2.dstnat_id == "*N3"
        assert res2.srcnat_id == "*N4"
        assert mock_nat_res.add.call_args_list[0].kwargs["place-before"] == "*5"
        assert mock_nat_res.add.call_args_list[1].kwargs["place-before"] == "*5"


def test_network_and_broadcast_always_excluded():
    with TestClient(app) as client:
        res = client.post(
            "/api/subnets",
            json={
                "name": "No Net/Bcast /29",
                "cidr": "192.0.2.0/29",
                "mikrotik_interface": "ether1",
                "exclude_network_broadcast": False,
            },
        )
        assert res.status_code == 201
        subnet = res.json()
        assert subnet["total_ips"] == 6
        ips = [x["ip_address"] for x in client.get("/api/ips/available").json()]
        assert "192.0.2.0" not in ips
        assert "192.0.2.7" not in ips
        assert ips[0] == "192.0.2.1"
        assert ips[-1] == "192.0.2.6"


def test_change_ip_to_lower_id_does_not_violate_unique_constraint():
    with TestClient(app) as client:
        s_res = client.post(
            "/api/subnets",
            json={
                "name": "Flush Order /29",
                "cidr": "203.0.113.0/29",
                "mikrotik_interface": "ether1",
            },
        )
        assert s_res.status_code == 201
        avail = client.get("/api/ips/available").json()
        lower_ip, higher_ip = avail[0], avail[1]
        assert lower_ip["id"] < higher_ip["id"]

        with patch(
            "app.routers.vms.ProxmoxClient.list_vms_and_containers",
            new=AsyncMock(
                return_value=[
                    ProxmoxVmInfo(
                        vmid=401,
                        node="pve1",
                        vm_type="qemu",
                        name="vm-flush",
                        status="running",
                        private_ip="10.0.0.41",
                    )
                ]
            ),
        ):
            assert client.post("/api/vms/sync").status_code == 200
        vm_id = client.get("/api/vms?archived=false").json()[0]["id"]

        # Assign higher_ip first, then change to lower_ip (triggers reverse-ID flush order)
        assert (
            client.post(
                f"/api/vms/{vm_id}/assign-ip",
                json={"public_ip_id": higher_ip["id"], "apply_mikrotik": False},
            ).status_code
            == 200
        )
        chg = client.post(
            f"/api/vms/{vm_id}/change-ip",
            json={
                "new_public_ip_id": lower_ip["id"],
                "apply_mikrotik": False,
                "update_cloudflare": False,
            },
        )
        assert chg.status_code == 200, chg.text
        assert chg.json()["vm"]["public_ip_address"] == lower_ip["ip_address"]


def test_mikrotik_remove_ignores_missing_item():
    from app.schemas.schemas import IntegrationSettingsOut
    from app.services.mikrotik_service import MikrotikClient

    cfg = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_rest=False,
    )
    mk = MikrotikClient(cfg)
    mock_addr_res = MagicMock()
    mock_addr_res.remove.side_effect = RuntimeError("Error: no such item")
    mock_nat_res = MagicMock()
    mock_nat_res.remove.side_effect = RuntimeError("Error: no such item")
    mock_api = MagicMock()
    mock_api.get_resource.side_effect = lambda path: mock_addr_res if path == "/ip/address" else mock_nat_res
    mock_pool = MagicMock()
    mock_pool.get_api.return_value = mock_api

    with patch.object(mk, "_create_pool", return_value=mock_pool):
        mk.remove_public_ip("*A1", "*N1", "*N2", "203.0.113.2", 29)


def test_mikrotik_remove_fallback_by_comment_api_and_rest():
    import httpx
    from app.schemas.schemas import IntegrationSettingsOut
    from app.services.mikrotik_service import MikrotikClient

    # 1. Binary API: IDs are stale -> falls back to comment/IP match
    cfg_bin = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_rest=False,
    )
    mk_bin = MikrotikClient(cfg_bin)
    mock_addr_res = MagicMock()
    mock_addr_res.get.return_value = [
        {"id": "*NEW_A", "address": "203.0.113.2/32", "comment": "PVE-Manager: vm1 (VMID 101)"},
        {"id": "*OTHER_A", "address": "203.0.113.3/29", "comment": "PVE-Manager: vm2 (VMID 102)"},
    ]

    def addr_remove(id):
        if id == "*STALE_A":
            raise RuntimeError("no such item")

    mock_addr_res.remove.side_effect = addr_remove

    mock_nat_res = MagicMock()
    mock_nat_res.get.return_value = [
        {"id": "*NEW_D", "dst-address": "203.0.113.2", "comment": "PVE-Manager IN: vm1 (203.0.113.2 -> 10.0.0.2)"},
        {"id": "*NEW_S", "to-addresses": "203.0.113.2", "comment": "PVE-Manager OUT: vm1 (10.0.0.2 -> 203.0.113.2)"},
        {"id": "*KEEP", "dst-address": "203.0.113.3", "comment": "Manual rule"},
    ]

    def nat_remove(id):
        if id in ("*STALE_D", "*STALE_S"):
            raise RuntimeError("no such item")

    mock_nat_res.remove.side_effect = nat_remove

    mock_api = MagicMock()
    mock_api.get_resource.side_effect = lambda path: mock_addr_res if path == "/ip/address" else mock_nat_res
    mock_pool = MagicMock()
    mock_pool.get_api.return_value = mock_api

    with patch.object(mk_bin, "_create_pool", return_value=mock_pool):
        mk_bin.remove_public_ip("*STALE_A", "*STALE_D", "*STALE_S", "203.0.113.2", 29)

    mock_addr_res.remove.assert_any_call(id="*NEW_A")
    mock_nat_res.remove.assert_any_call(id="*NEW_D")
    mock_nat_res.remove.assert_any_call(id="*NEW_S")
    assert all(c.kwargs.get("id") != "*KEEP" for c in mock_nat_res.remove.call_args_list)

    # 2. REST API: IDs are None -> falls back to GET + comment match
    cfg_rest = IntegrationSettingsOut(
        mikrotik_host="192.168.88.1",
        mikrotik_username="admin",
        mikrotik_password="secret",
        mikrotik_use_rest=True,
        mikrotik_rest_url="https://192.168.88.1/rest",
    )
    mk_rest = MikrotikClient(cfg_rest)
    mock_http = MagicMock()
    mock_http.__enter__ = MagicMock(return_value=mock_http)
    mock_http.__exit__ = MagicMock(return_value=None)
    mock_http.get.side_effect = [
        httpx.Response(
            200,
            json=[{".id": "*RA1", "address": "203.0.113.2/32", "comment": "PVE-Manager: vm1 (VMID 101)"}],
            request=httpx.Request("GET", "https://x"),
        ),
        httpx.Response(
            200,
            json=[
                {".id": "*RN1", "comment": "PVE-Manager IN: vm1 (203.0.113.2 -> 10.0.0.2)"},
                {".id": "*RN2", "comment": "PVE-Manager OUT: vm1 (10.0.0.2 -> 203.0.113.2)"},
            ],
            request=httpx.Request("GET", "https://x"),
        ),
    ]
    mock_http.delete.return_value = httpx.Response(204, request=httpx.Request("DELETE", "https://x"))
    with patch("app.services.mikrotik_service.httpx.Client", return_value=mock_http):
        mk_rest.remove_public_ip(None, None, None, "203.0.113.2", 29)
    deleted_urls = [c.args[0] for c in mock_http.delete.call_args_list]
    assert "https://192.168.88.1/rest/ip/address/*RA1" in deleted_urls
    assert "https://192.168.88.1/rest/ip/firewall/nat/*RN1" in deleted_urls
    assert "https://192.168.88.1/rest/ip/firewall/nat/*RN2" in deleted_urls


def test_mikrotik_config_normalization_ignores_volatile_and_dynamic():
    sections_a = {
        "/system/identity": [{"name": "Cliente-R1"}],
        "/ip/address": [
            {"id": "*1", "address": "192.168.88.1/24", "interface": "bridge", "dynamic": "false"},
            {"id": "*2", "address": "10.99.0.1/32", "interface": "ovpn-in", "dynamic": "true"},
        ],
        "/interface": [
            {"id": "*A", "name": "ether1", "tx-byte": "100", "rx-byte": "200", "uptime": "1h"},
        ],
    }
    sections_b = {
        "/system/identity": [{"name": "Cliente-R1"}],
        "/ip/address": [
            {"id": "*99", "address": "192.168.88.1/24", "interface": "bridge", "dynamic": False},
        ],
        "/interface": [
            {"id": "*Z", "name": "ether1", "tx-byte": "999999", "rx-byte": "888888", "uptime": "25d"},
        ],
    }
    text_a = normalize_mikrotik_sections(sections_a, identity="Cliente-R1", firmware_version="7.16")
    text_b = normalize_mikrotik_sections(sections_b, identity="Cliente-R1", firmware_version="7.16")
    assert text_a == text_b
    assert "10.99.0.1/32" not in text_a
    assert "tx-byte" not in text_a


def test_customer_routers_lifecycle_mikrotik_backup_diff_triggers_and_ubiquiti():
    with TestClient(app) as client:
        # Create MikroTik router & Ubiquiti router
        mk_res = client.post(
            "/api/routers",
            json={
                "name": "MikroTik Sede Acme",
                "vendor": "mikrotik",
                "model": "RB5009UG+S+",
                "location": "Milano",
                "management_host": "192.168.88.1",
                "management_port": 8728,
                "api_protocol": "routeros_api",
                "username": "admin",
                "password": "secret-password",
                "wan_ip": "93.1.2.3",
                "lan_subnet": "192.168.88.0/24",
                "auto_check_enabled": True,
                "check_interval_minutes": 30,
                "auto_save_on_change": False,
            },
        )
        assert mk_res.status_code == 201, mk_res.text
        mk = mk_res.json()
        assert mk["has_password"] is True
        assert "password" not in mk

        ub_res = client.post(
            "/api/routers",
            json={
                "name": "UniFi Dream Machine Beta",
                "vendor": "ubiquiti",
                "model": "UDM Pro",
                "management_host": "10.20.0.1",
                "api_protocol": "unifi_api",
                "wan_ip": "93.4.5.6",
            },
        )
        assert ub_res.status_code == 201, ub_res.text
        ub = ub_res.json()
        assert ub["vendor"] == "ubiquiti"

        stats = client.get("/api/dashboard/stats").json()
        assert stats["total_routers"] == 2
        assert stats["mikrotik_routers"] == 1
        assert stats["ubiquiti_routers"] == 1
        assert stats["routers_with_changes"] == 0

        # Manual backup for Ubiquiti
        ub_bk = client.post(
            f"/api/routers/{ub['id']}/backups/manual",
            json={"config_text": '{"hostname":"udm-beta","wan":"93.4.5.6"}', "notes": "Export iniziale"},
        )
        assert ub_bk.status_code == 201
        assert ub_bk.json()["version"] == 1

        # 1st check on MikroTik creates initial backup v1 + local file on disk
        snap_v1_text = "# MikroTik\n/ip/address\n  address=192.168.88.1/24 interface=bridge\n"
        snap_v1 = MikrotikConfigSnapshot(
            identity="Acme-R1",
            firmware_version="7.16.1",
            board_name="RB5009UG+S+",
            config_text=snap_v1_text,
            config_hash=hash_config_text(snap_v1_text),
            sections_read=10,
        )
        with patch(
            "app.services.router_config_service.MikrotikConfigReader.fetch_config_snapshot",
            return_value=snap_v1,
        ):
            chk1 = client.post(f"/api/routers/{mk['id']}/check-config")
            assert chk1.status_code == 200
            d1 = chk1.json()
            assert d1["status"] == "initial_backup"
            assert d1["changed"] is False
            assert d1["backup_created"]["version"] == 1
            local_file = d1["backup_created"]["local_file_path"]
            assert local_file and os.path.isfile(local_file)

        # Download local backup file
        dl = client.get(f"/api/routers/{mk['id']}/backups/{d1['backup_created']['id']}/download")
        assert dl.status_code == 200
        assert "192.168.88.1/24" in dl.text

        # 2nd check with unchanged config
        with patch(
            "app.services.router_config_service.MikrotikConfigReader.fetch_config_snapshot",
            return_value=snap_v1,
        ):
            chk2 = client.post(f"/api/routers/{mk['id']}/check-config")
            assert chk2.status_code == 200
            assert chk2.json()["status"] == "unchanged"

        # 3rd check via API trigger detects config drift
        snap_v2_text = (
            "# MikroTik\n"
            "/ip/address\n"
            "  address=192.168.88.1/24 interface=bridge\n"
            "/ip/firewall/filter\n"
            "  action=drop chain=input comment=\"Block test\"\n"
        )
        snap_v2 = MikrotikConfigSnapshot(
            identity="Acme-R1",
            firmware_version="7.16.1",
            board_name="RB5009UG+S+",
            config_text=snap_v2_text,
            config_hash=hash_config_text(snap_v2_text),
            sections_read=11,
        )
        with patch(
            "app.services.router_config_service.MikrotikConfigReader.fetch_config_snapshot",
            return_value=snap_v2,
        ):
            trig = client.post(f"/api/routers/{mk['id']}/trigger-check")
            assert trig.status_code == 200
            td = trig.json()
            assert td["status"] == "changed"
            assert td["changed"] is True
            assert "+2 / -0" in td["diff_summary"]
            assert "+/ip/firewall/filter" in td["diff_text"]
            assert td["change_event"]["trigger_type"] == "api_trigger"

        stats_changed = client.get("/api/dashboard/stats").json()
        assert stats_changed["routers_with_changes"] == 1

        # Accept detected changes -> saves backup v2 and clears alert
        acc = client.post(f"/api/routers/{mk['id']}/accept-changes")
        assert acc.status_code == 200
        assert acc.json()["version"] == 2

        stats_clean = client.get("/api/dashboard/stats").json()
        assert stats_clean["routers_with_changes"] == 0

        # Diff between v1 and v2
        bks = client.get(f"/api/routers/{mk['id']}/backups").json()
        assert len(bks) == 2
        diff_res = client.get(
            f"/api/routers/{mk['id']}/backups/diff?from_id={bks[1]['id']}&to_id={bks[0]['id']}"
        ).json()
        assert diff_res["changed"] is True
        assert diff_res["added_lines"] == 2

        # Batch trigger with auto_save_on_change=True on v3
        snap_v3_text = snap_v2_text + "  action=accept chain=forward\n"
        snap_v3 = MikrotikConfigSnapshot(
            identity="Acme-R1",
            firmware_version="7.16.2",
            board_name="RB5009UG+S+",
            config_text=snap_v3_text,
            config_hash=hash_config_text(snap_v3_text),
            sections_read=11,
        )
        with patch(
            "app.services.router_config_service.MikrotikConfigReader.fetch_config_snapshot",
            return_value=snap_v3,
        ):
            batch_trig = client.post(
                "/api/routers/triggers/run",
                json={"only_auto_enabled": True, "save_if_changed": True},
            )
            assert batch_trig.status_code == 200
            bt = batch_trig.json()
            assert bt["checked"] == 1
            assert bt["changed"] == 1
            assert bt["results"][0]["backup_created"]["version"] == 3

        # Backup export & restore includes customer routers and backups
        exported = client.get("/api/backup/export").json()
        assert len(exported["data"]["customer_routers"]) == 2
        assert len(exported["data"]["router_config_backups"]) == 4

        restore_res = client.post("/api/backup/restore", json=exported)
        assert restore_res.status_code == 200
        assert restore_res.json()["restored"]["customer_routers"] == 2
        assert restore_res.json()["restored"]["router_config_backups"] == 4


def test_ispconfig_servers_sync_client_mapping_aliases_quotas_and_summary():
    with TestClient(app) as client:
        # 1. Verify ISPConfig is seeded in service types
        st_names = [s["name"] for s in client.get("/api/service-types").json()]
        assert "ISPConfig" in st_names

        # 2. Sync two clients from Fatture in Cloud
        with patch(
            "app.routers.clients.FattureInCloudClient.list_clients",
            new=AsyncMock(
                return_value=[
                    FicClientInfo(fic_id=1001, name="Alpha Srl"),
                    FicClientInfo(fic_id=1002, name="Beta Snc"),
                ]
            ),
        ):
            assert client.post("/api/clients/sync").status_code == 200

        clients = client.get("/api/clients").json()
        alpha = next(c for c in clients if c["name"] == "Alpha Srl")
        beta = next(c for c in clients if c["name"] == "Beta Snc")

        # 3. Sync two VMs from Proxmox and mark both as ISPConfig
        pve_vms = [
            ProxmoxVmInfo(vmid=201, node="pve1", vm_type="qemu", name="isp-node-1", status="running", private_ip="10.0.1.10"),
            ProxmoxVmInfo(vmid=202, node="pve1", vm_type="lxc", name="isp-node-2", status="running", private_ip="10.0.1.11"),
        ]
        with patch("app.routers.vms.ProxmoxClient.list_vms_and_containers", new=AsyncMock(return_value=pve_vms)):
            assert client.post("/api/vms/sync").status_code == 200

        vms = client.get("/api/vms?archived=false").json()
        vm1 = next(v for v in vms if v["proxmox_vmid"] == 201)
        vm2 = next(v for v in vms if v["proxmox_vmid"] == 202)
        for v in (vm1, vm2):
            assert client.patch(f"/api/vms/{v['id']}", json={"service_type": "ISPConfig"}).status_code == 200

        stats = client.get("/api/dashboard/stats").json()
        assert stats["total_ispconfig_servers"] == 2

        # 4. Configure API on vm1 and vm2
        cfg1 = client.put(
            f"/api/ispconfig/servers/{vm1['id']}/config",
            json={
                "api_url": "https://10.0.1.10:8080",
                "username": "remote_ro",
                "password": "secret",
                "verify_ssl": False,
            },
        )
        assert cfg1.status_code == 200
        assert cfg1.json()["configured"] is True
        assert cfg1.json()["api_url"] == "https://10.0.1.10:8080/remote/json.php"

        # 5. Test connection and sync vm1 with mocked snapshot
        with patch(
            "app.routers.ispconfig.IspConfigClient.test_connection",
            new=AsyncMock(return_value={"api_url": "https://10.0.1.10:8080/remote/json.php", "servers": [{"server_id": 1, "server_name": "isp1"}]}),
        ):
            t_res = client.post(f"/api/ispconfig/servers/{vm1['id']}/test")
            assert t_res.status_code == 200
            assert t_res.json()["ok"] is True

        snap1 = IspConfigSnapshot(
            clients=[
                {"client_id": 1, "sys_groupid": 10, "username": "u_alpha", "company_name": "Alpha Srl", "locked": "n", "canceled": "n"},
                {"client_id": 2, "sys_groupid": 20, "username": "u_shared", "company_name": "Shared", "locked": "n", "canceled": "n"},
            ],
            web_domains=[
                {"domain_id": 11, "sys_groupid": 10, "domain": "alpha.it", "type": "vhost", "php": "php-fpm", "ssl": "y", "ssl_letsencrypt": "y", "hd_quota": 5000, "active": "y"},
                {"domain_id": 12, "sys_groupid": 20, "domain": "beta-shop.it", "type": "vhost", "php": "php-fpm", "ssl": "y", "ssl_letsencrypt": "n", "hd_quota": 2000, "active": "y"},
                {"domain_id": 13, "sys_groupid": 10, "domain": "old-alpha.it", "type": "vhost", "active": "n"},
            ],
            ftp_users=[
                {"ftp_user_id": 21, "sys_groupid": 10, "parent_domain_id": 11, "username": "alpha_ftp", "dir": "/var/www/alpha.it", "active": "y"},
            ],
            shell_users=[
                {"shell_user_id": 31, "sys_groupid": 10, "parent_domain_id": 11, "username": "alpha_ssh", "chroot": "jailkit", "active": "y"},
            ],
            db_users=[
                {"database_user_id": 41, "sys_groupid": 10, "database_user": "c10_dbu"},
            ],
            databases=[
                {"database_id": 51, "sys_groupid": 10, "parent_domain_id": 11, "database_name": "c10_wp", "database_user_id": 41, "type": "mysql", "database_quota": 1000, "active": "y"},
            ],
            mail_domains=[
                {"domain_id": 61, "sys_groupid": 10, "domain": "alpha.it", "active": "y"},
                {"domain_id": 62, "sys_groupid": 20, "domain": "beta-shop.it", "active": "y"},
            ],
            mailboxes=[
                {"mailuser_id": 71, "sys_groupid": 10, "email": "info@alpha.it", "name": "Info", "quota": 1073741824, "postfix": "y"},
                {"mailuser_id": 72, "sys_groupid": 10, "email": "sales@alpha.it", "name": "Sales", "quota": 536870912, "postfix": "y"},
                {"mailuser_id": 73, "sys_groupid": 20, "email": "ordini@beta-shop.it", "name": "Ordini", "quota": 1073741824, "postfix": "y"},
            ],
            mail_aliases=[
                {"forwarding_id": 81, "sys_groupid": 10, "type": "alias", "source": "contatti@alpha.it", "destination": "info@alpha.it", "active": "y"},
            ],
            mail_forwards=[
                {"forwarding_id": 82, "sys_groupid": 20, "type": "forward", "source": "support@beta-shop.it", "destination": "ext@gmail.com", "active": "y"},
            ],
            disk_partitions=[
                {"filesystem": "/dev/sda1", "mountpoint": "/", "total_mb": 102400.0, "used_mb": 40960.0, "available_mb": 61440.0, "used_percent": 40.0}
            ],
            web_usage_by_domain={"alpha.it": 1250.5, "beta-shop.it": 300.0},
            db_usage_by_name={"c10_wp": 120.25},
            mail_usage_by_email={"info@alpha.it": 250.0, "sales@alpha.it": 50.0, "ordini@beta-shop.it": 100.0},
        )
        with patch("app.services.ispconfig_service.IspConfigClient.fetch_full_snapshot", new=AsyncMock(return_value=snap1)):
            s1 = client.post(f"/api/ispconfig/servers/{vm1['id']}/sync")
            assert s1.status_code == 200, s1.text
            sd = s1.json()
            assert sd["panel_users"] == 2
            assert sd["web_domains"] == 3
            assert sd["mail_forwards"] == 2

        detail = client.get(f"/api/ispconfig/servers/{vm1['id']}/detail").json()
        assert detail["server"]["total_web_used_mb"] == 1550.5
        assert detail["server"]["total_db_used_mb"] == 120.25
        assert detail["server"]["total_mail_used_mb"] == 400.0
        assert len(detail["server"]["disk_partitions"]) == 1

        # 6. Map panel user u_alpha -> Alpha Srl (inherits to web, ftp, ssh, db, mail)
        #    and direct override web domain beta-shop.it + mail domain beta-shop.it -> Beta Snc
        pu_alpha = next(p for p in detail["panel_users"] if p["username"] == "u_alpha")
        wd_beta = next(w for w in detail["web_domains"] if w["domain"] == "beta-shop.it")
        md_beta = next(m for m in detail["mail_domains"] if m["domain"] == "beta-shop.it")

        assert client.patch(f"/api/ispconfig/panel-users/{pu_alpha['id']}/client", json={"client_id": alpha["id"]}).status_code == 200
        assert client.patch(f"/api/ispconfig/web-domains/{wd_beta['id']}/client", json={"client_id": beta["id"]}).status_code == 200
        assert client.patch(f"/api/ispconfig/mail-domains/{md_beta['id']}/client", json={"client_id": beta["id"]}).status_code == 200

        # 7. Re-sync vm1 and verify client mappings are preserved!
        with patch("app.services.ispconfig_service.IspConfigClient.fetch_full_snapshot", new=AsyncMock(return_value=snap1)):
            assert client.post(f"/api/ispconfig/servers/{vm1['id']}/sync").status_code == 200

        summaries = client.get("/api/ispconfig/client-summary?only_active=true").json()
        alpha_sum = next(c for c in summaries if c["client_id"] == alpha["id"])
        beta_sum = next(c for c in summaries if c["client_id"] == beta["id"])

        assert alpha_sum["total_servers"] == 1
        assert alpha_sum["total_web_domains"] == 1  # old-alpha.it excluded by only_active=true
        assert alpha_sum["total_ftp_users"] == 1
        assert alpha_sum["total_shell_users"] == 1
        assert alpha_sum["total_db_users"] == 1
        assert alpha_sum["total_databases"] == 1
        assert alpha_sum["total_mail_domains"] == 1
        assert alpha_sum["total_mailboxes"] == 2
        assert alpha_sum["total_mail_forwards"] == 1
        assert alpha_sum["total_used_mb"] == 1670.75  # 1250.5 web + 120.25 db + 300 mail

        assert beta_sum["total_web_domains"] == 1
        assert beta_sum["total_mail_domains"] == 1
        assert beta_sum["total_mailboxes"] == 1
        assert beta_sum["total_mail_forwards"] == 1

        # Verify detailed service lists for report
        alpha_srv = alpha_sum["servers"][0]
        assert alpha_srv["panel_users"] == ["u_alpha"]
        assert alpha_srv["web_domains"] == ["alpha.it"]
        assert alpha_srv["ftp_users"] == ["alpha_ftp"]
        assert alpha_srv["shell_users"] == ["alpha_ssh"]
        assert alpha_srv["db_users"] == ["c10_dbu"]
        assert alpha_srv["databases"] == ["c10_wp"]
        assert alpha_srv["mail_domains"] == ["alpha.it"]
        assert set(alpha_srv["mailboxes"]) == {"info@alpha.it", "sales@alpha.it"}
        assert alpha_srv["mail_forwards"] == ["contatti@alpha.it -> info@alpha.it"]

        # Verify assigned=yes / assigned=no / vm_id filters
        assigned_yes = client.get("/api/ispconfig/client-summary?assigned=yes").json()
        assert all(item["client_id"] is not None for item in assigned_yes)
        assert len(assigned_yes) == 2

        assigned_no = client.get("/api/ispconfig/client-summary?assigned=no").json()
        assert len(assigned_no) == 1
        assert assigned_no[0]["client_id"] is None
        assert assigned_no[0]["total_panel_users"] == 1  # u_shared

        by_vm1 = client.get(f"/api/ispconfig/client-summary?vm_id={vm1['id']}&assigned=yes").json()
        assert len(by_vm1) == 2
        by_vm2 = client.get(f"/api/ispconfig/client-summary?vm_id={vm2['id']}").json()
        assert by_vm2 == []

        # 8. Export & restore includes ISPConfig data
        exported = client.get("/api/backup/export").json()
        assert len(exported["data"]["ispconfig_servers"]) == 1
        assert len(exported["data"]["ispconfig_web_domains"]) == 3
        restore_res = client.post("/api/backup/restore", json=exported)
        assert restore_res.status_code == 200
        assert restore_res.json()["restored"]["ispconfig_servers"] == 1
        assert restore_res.json()["restored"]["ispconfig_web_domains"] == 3


def test_ispconfig_collect_monitor_stats_and_warning():
    import asyncio
    from app.services.ispconfig_service import IspConfigClient, IspConfigSnapshot

    cli = IspConfigClient("https://isp.example.it:8080", "user", "pass")

    # 1. Valid monitor_data_get responses (nested user map for harddisk_quota, email-keyed mail_quota)
    snap = IspConfigSnapshot()
    responses = {
        "disk_usage": {
            "data": [
                {"fs": "udev", "mounted": "/dev", "size": "0", "used": "0", "available": "0", "percent": "0%"},
                {"fs": "/dev/vda1", "mounted": "/", "size": "50GB", "used": "10,5GB", "available": "39,5GB", "percent": "21%"},
            ]
        },
        "harddisk_quota": {"data": {"user": {"web1": {"used": 20480, "soft": 102400, "hard": 102400}}}},
        "database_size": {"data": [{"database_name": "c1db", "size": 5242880}]},
        "mail_quota": {"data": {"info@example.it": {"used": 10485760}}},
    }

    async def fake_call(_client, _method, payload):
        return responses[payload["type"]]

    with patch.object(cli, "_call", side_effect=fake_call):
        asyncio.run(cli._collect_monitor_stats(MagicMock(), "sess1", 1, snap))

    assert len(snap.disk_partitions) == 2
    assert snap.disk_partitions[0]["mountpoint"] == "/"
    assert snap.disk_partitions[0]["total_mb"] == 51200.0
    assert snap.disk_partitions[0]["used_mb"] == 10752.0
    assert snap.web_usage_by_user["web1"] == 20.0
    assert snap.db_usage_by_name["c1db"] == 5.0
    assert snap.mail_usage_by_email["info@example.it"] == 10.0
    assert snap.warnings == []

    # 2. Missing monitor_data_get adds clear warning
    snap_err = IspConfigSnapshot()
    with patch.object(cli, "_call", side_effect=RuntimeError("Method monitor_data_get does not exist")):
        asyncio.run(cli._collect_monitor_stats(MagicMock(), "sess1", 1, snap_err))
    assert len(snap_err.warnings) == 1
    assert "custom_monitor.inc.php" in snap_err.warnings[0]


def test_router_config_ignores_volatile_runtime_fields():
    from app.services.router_config_service import compute_config_diff, hash_config_text, normalize_mikrotik_sections

    base_sections = {
        "/system/ntp/client": {
            "enabled": True,
            "freq-drift": "11.232",
            "mode": "unicast",
            "servers": "time.ien.it",
            "synced-server": "time.ien.it",
            "synced-stratum": "2",
            "system-offset": "-1.372",
            "vrf": "main",
        },
        "/interface": [
            {
                "name": "ether5",
                "comment": "1-VLAN-UFFICI",
                "fp-rps-drop": "0",
                "tx-queue-drop": "252122",
                "mtu": "1500",
            }
        ],
        "/interface/bridge/port": [
            {
                ".nextid": "*3",
                "bridge": "bridge",
                "interface": "ether5",
                "debug-info": "prio 0x80\ntimers: helloWhen: 2",
                "last-topology-change": "6d14h54m47s",
                "rx-bpdu": "286155",
                "rx-tc": "814",
                "tx-bpdu": "3",
                "tx-tc": "2",
                "role": "root-port",
                "path-cost": "10",
            }
        ],
        "/ip/dns": {"servers": "1.1.1.1", "cache-used": "64", "dynamic-servers": "172.20.10.40"},
        "/ip/pool": [{"name": "LAN-1", "ranges": "192.168.1.185-192.168.1.192", "available": "0", "total": "61", "used": "61"}],
        "/system/scheduler": [
            {"name": "Send Login alert", "comment": "2026-12-17 14:56:26", "on-event": "/system script run check_and_mail"}
        ],
    }

    changed_volatile_sections = {
        "/system/ntp/client": {
            "enabled": True,
            "freq-drift": "9.071",
            "mode": "unicast",
            "servers": "time.ien.it",
            "synced-server": "time.ien.it",
            "synced-stratum": "2",
            "system-offset": "-1.833",
            "vrf": "main",
        },
        "/interface": [
            {
                "name": "ether5",
                "comment": "1-VLAN-UFFICI",
                "fp-rps-drop": "1",
                "tx-queue-drop": "334341",
                "mtu": "1500",
            }
        ],
        "/interface/bridge/port": [
            {
                ".nextid": "*3",
                "bridge": "bridge",
                "interface": "ether5",
                "debug-info": "prio 0x80\ntimers: helloWhen: 1",
                "last-topology-change": "1w3d16h12m31s",
                "rx-bpdu": "461141",
                "rx-tc": "935",
                "tx-bpdu": "4",
                "tx-tc": "2",
                "role": "root-port",
                "path-cost": "10",
            }
        ],
        "/ip/dns": {"servers": "1.1.1.1", "cache-used": "72", "dynamic-servers": "10.0.0.1"},
        "/ip/pool": [{"name": "LAN-1", "ranges": "192.168.1.185-192.168.1.192", "available": "1", "total": "61", "used": "60"}],
        "/system/scheduler": [
            {"name": "Send Login alert", "comment": "2026-12-19 20:51:05", "on-event": "/system script run check_and_mail"}
        ],
    }

    txt1 = normalize_mikrotik_sections(base_sections, identity="r1", firmware_version="7.16")
    txt2 = normalize_mikrotik_sections(changed_volatile_sections, identity="r1", firmware_version="7.16")
    assert hash_config_text(txt1) == hash_config_text(txt2)
    diff_text, added, removed, _ = compute_config_diff(txt1, txt2)
    assert diff_text == ""
    assert added == 0 and removed == 0

    # Real config change MUST still be detected
    real_change = {**changed_volatile_sections, "/ip/dns": {"servers": "9.9.9.9", "cache-used": "72"}}
    txt3 = normalize_mikrotik_sections(real_change, identity="r1", firmware_version="7.16")
    assert hash_config_text(txt1) != hash_config_text(txt3)


def test_router_detect_info_and_version_check_on_sync():
    from app.services.router_config_service import MikrotikConfigSnapshot, hash_config_text

    with TestClient(app) as client:
        # 1. detect-info endpoint
        with patch(
            "app.services.router_config_service.MikrotikConfigReader.test_connection",
            return_value={
                "identity": "GW-Sede",
                "version": "7.15.3 (stable)",
                "board_name": "RB5009UG+S+",
                "model": "RB5009UG+S+IN",
                "serial_number": "SN12345",
            },
        ):
            det = client.post(
                "/api/routers/detect-info",
                json={
                    "vendor": "mikrotik",
                    "management_host": "192.168.88.1",
                    "management_port": 8728,
                    "api_protocol": "routeros_api",
                    "username": "admin",
                    "password": "pw",
                },
            )
            assert det.status_code == 200
            assert det.json()["model"] == "RB5009UG+S+IN"
            assert det.json()["version"] == "7.15.3 (stable)"

        # 2. Create router and run initial check + version-change check
        cr = client.post(
            "/api/routers",
            json={
                "name": "GW-Sede",
                "vendor": "mikrotik",
                "model": "RB5009UG+S+IN",
                "management_host": "192.168.88.1",
                "management_port": 8728,
                "api_protocol": "routeros_api",
                "username": "admin",
                "password": "pw",
            },
        )
        assert cr.status_code == 201
        rid = cr.json()["id"]

        cfg_v1 = "# Identity: GW-Sede\n# RouterOS: 7.15.3 (stable)\n"
        snap1 = MikrotikConfigSnapshot(
            identity="GW-Sede",
            firmware_version="7.15.3 (stable)",
            board_name="RB5009UG+S+IN",
            config_text=cfg_v1,
            config_hash=hash_config_text(cfg_v1),
            sections_read=1,
        )
        with patch("app.services.router_config_service.MikrotikConfigReader.fetch_config_snapshot", return_value=snap1):
            c1 = client.post(f"/api/routers/{rid}/check-config")
            assert c1.status_code == 200
            assert c1.json()["router"]["firmware_version"] == "7.15.3 (stable)"

        cfg_v2 = "# Identity: GW-Sede\n# RouterOS: 7.16.1 (stable)\n"
        snap2 = MikrotikConfigSnapshot(
            identity="GW-Sede",
            firmware_version="7.16.1 (stable)",
            board_name="RB5009UG+S+IN",
            config_text=cfg_v2,
            config_hash=hash_config_text(cfg_v2),
            sections_read=1,
        )
        with patch("app.services.router_config_service.MikrotikConfigReader.fetch_config_snapshot", return_value=snap2):
            c2 = client.post(f"/api/routers/{rid}/check-config")
            assert c2.status_code == 200
            assert c2.json()["changed"] is True
            assert "7.15.3 (stable) -> 7.16.1 (stable)" in (c2.json()["diff_summary"] or "")
            assert c2.json()["router"]["firmware_version"] == "7.16.1 (stable)"


def test_unifi_detect_info_and_config_snapshot():
    import httpx
    from app.models import CustomerRouter
    from app.services.router_config_service import UniFiConfigReader

    router = CustomerRouter(
        name="UDM Sede",
        vendor="ubiquiti",
        management_host="192.168.1.1",
        management_port=443,
        api_protocol="unifi_api",
        use_ssl=True,
        verify_ssl=False,
        username="localadmin",
        password="secret",
    )
    reader = UniFiConfigReader(router)

    mock_http = MagicMock()
    mock_http.__enter__ = MagicMock(return_value=mock_http)
    mock_http.__exit__ = MagicMock(return_value=None)
    mock_http.headers = {}
    mock_http.post.return_value = httpx.Response(
        200,
        headers={"x-csrf-token": "tok123"},
        request=httpx.Request("POST", "https://192.168.1.1/api/auth/login"),
    )

    def fake_get(url, **kwargs):
        if url.endswith("/stat/device"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "name": "UDM-Pro-Sede",
                            "type": "udm",
                            "model": "UDMPRO",
                            "version": "4.0.21",
                            "serial": "UDM123456",
                            "wan1": {"ip": "203.0.113.10"},
                        }
                    ]
                },
                request=httpx.Request("GET", url),
            )
        if url.endswith("/rest/networkconf"):
            return httpx.Response(
                200,
                json={"data": [{"_id": "abc", "name": "LAN", "ip_subnet": "192.168.1.1/24", "uptime": 12345}]},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    mock_http.get.side_effect = fake_get

    with patch("app.services.router_config_service.httpx.Client", return_value=mock_http):
        info = reader.test_connection()
        assert info["model"] == "UDMPRO"
        assert info["version"] == "4.0.21"
        assert info["serial_number"] == "UDM123456"

        snap = reader.fetch_config_snapshot()
        assert snap.board_name == "UDMPRO"
        assert snap.firmware_version == "4.0.21"
        assert "[networkconf]" in snap.config_text
        assert "192.168.1.1/24" in snap.config_text
        assert "uptime" not in snap.config_text


def test_client_services_endpoint_and_extensible_registry():
    from app.database import SessionLocal
    from app.models import (
        CustomerRouter,
        IspConfigDatabase,
        IspConfigMailDomain,
        IspConfigMailbox,
        IspConfigServer,
        IspConfigWebDomain,
    )
    from app.schemas.schemas import ClientServiceItemOut
    from app.services.client_services_registry import CLIENT_SERVICE_PROVIDERS, ClientServiceProvider

    with TestClient(app) as client:
        with patch(
            "app.routers.clients.FattureInCloudClient.list_clients",
            new=AsyncMock(return_value=[FicClientInfo(fic_id=900, name="Cliente Servizi Srl")]),
        ):
            assert client.post("/api/clients/sync").status_code == 200
        cid = client.get("/api/clients").json()[0]["id"]

        with patch(
            "app.routers.vms.ProxmoxClient.list_vms_and_containers",
            new=AsyncMock(
                return_value=[
                    ProxmoxVmInfo(vmid=501, node="pve1", vm_type="qemu", name="vm-cl", status="running"),
                    ProxmoxVmInfo(vmid=502, node="pve1", vm_type="lxc", name="lxc-cl", status="running"),
                ]
            ),
        ):
            assert client.post("/api/vms/sync").status_code == 200

        vms = client.get("/api/vms?archived=false").json()
        vm_q = next(v for v in vms if v["proxmox_vmid"] == 501)
        vm_l = next(v for v in vms if v["proxmox_vmid"] == 502)
        client.patch(f"/api/vms/{vm_q['id']}", json={"ownership_type": "client", "client_id": cid})
        client.patch(f"/api/vms/{vm_l['id']}", json={"ownership_type": "client", "client_id": cid})

        db = SessionLocal()
        try:
            srv = IspConfigServer(vm_id=vm_q["id"], api_url="https://isp.test:8080/remote/json.php")
            db.add(srv)
            db.flush()
            db.add(IspConfigWebDomain(server_id=srv.id, isp_domain_id=1, domain="cliente.it", active=True, mapped_client_id=cid))
            db.add(IspConfigDatabase(server_id=srv.id, isp_database_id=1, database_name="c_db", active=True, mapped_client_id=cid))
            db.add(IspConfigMailDomain(server_id=srv.id, isp_mail_domain_id=1, domain="cliente.it", active=True, mapped_client_id=cid))
            db.add(IspConfigMailbox(server_id=srv.id, isp_mailuser_id=1, email="info@cliente.it", domain="cliente.it", active=True))
            db.add(CustomerRouter(name="Router Cliente", vendor="mikrotik", client_id=cid, management_host="10.0.0.1"))
            db.commit()
        finally:
            db.close()

        res = client.get(f"/api/clients/{cid}/services")
        assert res.status_code == 200
        data = res.json()
        assert data["total_services"] == 6
        by_key = {s["key"]: s for s in data["sections"]}
        assert by_key["vms"]["count"] == 1
        assert by_key["lxc"]["count"] == 1
        assert by_key["web_domains"]["items"][0]["title"] == "cliente.it"
        assert by_key["databases"]["items"][0]["title"] == "c_db"
        assert by_key["mailboxes"]["items"][0]["title"] == "info@cliente.it"
        assert by_key["routers"]["items"][0]["title"] == "Router Cliente"

        # Verify extensibility: adding a custom provider automatically exposes a new section
        custom = ClientServiceProvider(
            key="custom_vpn",
            label="VPN Dedicate",
            icon="shield",
            loader=lambda _db, _cid: [ClientServiceItemOut(id="v1", title="wg-cliente", status="Attiva")],
        )
        CLIENT_SERVICE_PROVIDERS.append(custom)
        try:
            res2 = client.get(f"/api/clients/{cid}/services")
            assert res2.status_code == 200
            assert res2.json()["total_services"] == 7
            assert any(s["key"] == "custom_vpn" and s["count"] == 1 for s in res2.json()["sections"])
        finally:
            CLIENT_SERVICE_PROVIDERS.remove(custom)
