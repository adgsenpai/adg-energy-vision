package za.co.adgstudios.energyvision;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.TextView;

public class MainActivity extends Activity {
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        startService(new Intent(this, CameraService.class));
    }

    @Override protected void onResume() {
        super.onResume();
        TextView t = new TextView(this);
        t.setPadding(40, 40, 40, 40);
        t.setTextSize(18);
        String ip = CameraService.wifiIp(this);
        t.setText("ADG Energy Vision Camera\n\n" + (ip == null ? "Wi-Fi: not connected" : "http://" + ip + ":" + HttpServer.PORT)
                + "\n\nRuns in the background. You can close this screen.\n\nMade with love by ADGSTUDIOS");
        setContentView(t);
    }
}
