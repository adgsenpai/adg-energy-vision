package za.co.adgstudios.energyviewer;

import android.Manifest;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

/** Shows the dashboard. Notifications come from AlertJob, which uses the same sign-in. */
public class MainActivity extends Activity {
    private WebView web;
    private String server;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        server = getString(R.string.server);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.bg));
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.bg));
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
        // Android 15 draws apps behind the system bars and the keyboard.
        if (Build.VERSION.SDK_INT >= 30) root.setOnApplyWindowInsetsListener((v, in) -> {
            Insets i = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return WindowInsets.CONSUMED;
        });
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri home = Uri.parse(server), u = r.getUrl();
                if (home.getScheme().equals(u.getScheme()) && home.getAuthority().equals(u.getAuthority())) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (ActivityNotFoundException ignored) { }
                return true;
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (!r.isForMainFrame()) return;
                v.loadDataWithBaseURL(server, "<body style='background:#0c0f12;color:#eef2f5;font:18px sans-serif;padding:15vh 24px;text-align:center'>"
                        + "<h2>No connection</h2><p>Check your internet, then try again.</p><p><a style='color:#ffc83d' href='" + server + "'>Try again</a></p>", "text/html", "utf-8", server);
            }
            @Override public void onPageFinished(WebView v, String url) {
                CookieManager.getInstance().flush();
                AlertJob.checkSoon(MainActivity.this);
            }
        });
        web.setDownloadListener((url, agent, disposition, mime, size) -> {
            if (!url.startsWith(server + "/")) return;
            DownloadManager.Request q = new DownloadManager.Request(Uri.parse(url));
            q.addRequestHeader("Cookie", CookieManager.getInstance().getCookie(url));
            q.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            q.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, URLUtil.guessFileName(url, disposition, mime));
            getSystemService(DownloadManager.class).enqueue(q);
            Toast.makeText(this, "Saving to Downloads", Toast.LENGTH_SHORT).show();
        });
        AlertJob.channels(this);
        AlertJob.schedule(this);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, 1);
        if (state == null || web.restoreState(state) == null) web.loadUrl(server + "/");
    }

    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); web.saveState(b); }
    @Override protected void onResume() { super.onResume(); web.onResume(); }
    @Override protected void onPause() { web.onPause(); CookieManager.getInstance().flush(); super.onPause(); }
    @Override protected void onDestroy() { web.destroy(); super.onDestroy(); }
}
