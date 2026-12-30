package za.co.adgstudios.energyvision;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Boot, app update and watchdog alarm all land here; starting a running service is harmless. */
public class StartReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) { c.startService(new Intent(c, CameraService.class)); }
}
