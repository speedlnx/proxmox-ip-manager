<?php
/**
 * Custom ISPConfig 3.2+ Remote API extension to expose monitor_data_get().
 *
 * Install on the ISPConfig panel server WITHOUT overwriting the native monitor.inc.php:
 *   cp custom_monitor.inc.php /usr/local/ispconfig/interface/lib/classes/remote.d/custom_monitor.inc.php
 *   chown ispconfig:ispconfig /usr/local/ispconfig/interface/lib/classes/remote.d/custom_monitor.inc.php
 *   chmod 640 /usr/local/ispconfig/interface/lib/classes/remote.d/custom_monitor.inc.php
 *
 * Requires the Remote User to have "Server functions" (server_get) permission enabled.
 */

class remoting_custom_monitor extends remoting {

    public function monitor_data_get($session_id, $server_id, $type) {
        global $app;

        if (!$this->checkPerm($session_id, 'server_get')) {
            throw new SoapFault('permission_denied', 'You do not have the permissions to access this function.');
        }

        $allowed_types = array('disk_usage', 'harddisk_quota', 'database_size', 'mail_quota');
        $type = trim((string)$type);
        if (!in_array($type, $allowed_types, true)) {
            throw new SoapFault('invalid_type', 'Unsupported monitor_data type.');
        }

        $server_id = intval($server_id);
        $rec = $app->db->queryOneRecord(
            "SELECT data FROM monitor_data WHERE server_id = ? AND type = ? ORDER BY created DESC LIMIT 1",
            $server_id,
            $type
        );

        if (!$rec || empty($rec['data'])) {
            return array('data' => array());
        }

        $unserialized = @unserialize($rec['data']);
        if ($unserialized === false && $rec['data'] !== 'b:0;') {
            $unserialized = @unserialize(stripslashes($rec['data']));
        }
        if (!is_array($unserialized)) {
            return array('data' => array());
        }

        return array('data' => $unserialized);
    }
}
