package za.co.adgstudios.energyvision;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.net.wifi.WifiConfiguration;
import android.net.wifi.WifiManager;

/** Sets the API token and, optionally, joins a WPA2 network over adb (see scripts/provision.sh). */
public class ProvisionReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        boolean ok = new Config(c).setToken(i.getStringExtra("token"));
        String ssid = i.getStringExtra("ssid"), psk = i.getStringExtra("psk");
        if (ssid != null && psk != null) ok &= join((WifiManager) c.getSystemService(Context.WIFI_SERVICE), ssid, psk, i.getStringExtra("bssid"));
        c.startService(new Intent(c, CameraService.class));
        setResultCode(ok ? 1 : 2);
    }

    private static boolean join(WifiManager wifi, String ssid, String psk, String bssid) {
        WifiConfiguration w = new WifiConfiguration();
        w.SSID = '"' + ssid + '"';
        w.preSharedKey = '"' + psk + '"';
        w.BSSID = bssid; // null: any access point
        w.priority = 100;
        // Strict WPA2-PSK/CCMP: the defaults also offer EAP and TKIP.
        w.allowedKeyManagement.set(WifiConfiguration.KeyMgmt.WPA_PSK);
        w.allowedProtocols.set(WifiConfiguration.Protocol.RSN);
        w.allowedPairwiseCiphers.set(WifiConfiguration.PairwiseCipher.CCMP);
        w.allowedGroupCiphers.set(WifiConfiguration.GroupCipher.CCMP);
        w.allowedGroupCiphers.set(WifiConfiguration.GroupCipher.TKIP);
        if (wifi.getConfiguredNetworks() != null)
            for (WifiConfiguration old : wifi.getConfiguredNetworks())
                if (w.SSID.equals(old.SSID)) wifi.removeNetwork(old.networkId);
        int id = wifi.addNetwork(w);
        // false: other saved networks stay enabled.
        return id >= 0 && wifi.enableNetwork(id, false) && wifi.saveConfiguration() && wifi.reconnect();
    }
}
