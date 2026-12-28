package io.github.kunjan2003.traceleaf;

import android.annotation.SuppressLint;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Message;
import android.util.Base64;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.Profile;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebSettingsCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import io.github.kunjan2003.traceleaf.core.Filters;
import io.github.kunjan2003.traceleaf.core.Streams;
import io.github.kunjan2003.traceleaf.core.Vault;

/** Sets up web pages and answers what they ask for. */
final class Pages {
    static volatile Filters filters;
    final MainActivity app;
    final List<Media.Seen> seen = Collections.synchronizedList(new ArrayList<>());

    Pages(MainActivity app) { this.app = app; }

    static boolean canHide() { return WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE); }

    CookieManager cookies(Tab tab) {
        return tab.hidden ? ProfileStore.getInstance().getOrCreateProfile("private").getCookieManager() : CookieManager.getInstance();
    }

    @SuppressLint("SetJavaScriptEnabled")
    Tab make(boolean hidden) {
        // Pages follow the theme of the view they are in, so forced dark pages need a dark one.
        boolean dark = app.store.on("dark", false);
        WebView web = new WebView(dark ? new android.view.ContextThemeWrapper(app, android.R.style.Theme_DeviceDefault_NoActionBar) : app);
        if (hidden) WebViewCompat.setProfile(web, ProfileStore.getInstance().getOrCreateProfile("private").getName());
        Tab tab = new Tab(web, hidden);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setSupportMultipleWindows(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setTextZoom(app.store.prefs.getInt("zoom", 100));
        if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING)) WebSettingsCompat.setAlgorithmicDarkeningAllowed(settings, dark);
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) && WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            WebViewCompat.addWebMessageListener(web, "traceleafApp", Set.of("*"), (view, message, origin, main, reply) -> {
                try {
                    JSONArray ask = new JSONArray(message.getData());
                    String answer = told(tab, ask, origin.toString(), main);
                    if (answer != null) reply.postMessage(new JSONArray().put(ask.getInt(0)).put(answer).toString());
                } catch (JSONException ignored) { } // a page can send anything
            });
            String script = app.store.asset("phone.js").replace("/*LOGINS*/", app.store.asset("logins.js")).replace("/*VIDEOS*/", app.store.asset("videos.js"));
            WebViewCompat.addDocumentStartJavaScript(web, script, Set.of("*"));
        }
        web.setWebViewClient(new Client(tab));
        web.setWebChromeClient(new Chrome(tab));
        web.setDownloadListener((link, agent, disposition, type, length) -> app.download(tab, link, agent, disposition, type));
        web.setOnLongClickListener(view -> app.pressed(tab, web.getHitTestResult()));
        return tab;
    }

    /** A message from the shared page scripts. The origin comes from the engine, so a page cannot fake it. */
    private String told(Tab tab, JSONArray ask, String origin, boolean main) throws JSONException {
        Filters rules = blocking(tab) ? filters : null;
        switch (ask.getString(1)) {
            case "entered":
                if (main && ask.getString(2).equals(Vault.origin(origin))) app.panels.loginEntered(tab, ask.getString(2), ask.getString(3), ask.getString(4));
                return null;
            case "video":
                if (main) app.videoEvent(tab, ask.getString(2));
                return null;
            case "adRules":
                return rules == null ? "null" : new JSONObject().put("hide", new JSONArray(rules.hidden(tab.page))).put("generichide", !rules.generic(tab.page)).toString();
            case "adBoxes": {
                if (rules == null) return "[]";
                JSONArray names = new JSONArray(ask.getString(3));
                return new JSONArray(rules.hidden(tab.page, words(names.getJSONArray(0)), words(names.getJSONArray(1)))).toString();
            }
            case "file":
                if (tab.saving) { tab.saving = false; app.saveData(ask.getString(2), ask.getString(3)); }
                return null;
            default: return null;
        }
    }

    private static List<String> words(JSONArray list) {
        List<String> found = new ArrayList<>();
        for (int i = 0; i < list.length(); i++) found.add(list.optString(i));
        return found;
    }

    boolean blocking(Tab tab) { return app.store.on("block", true) && !app.allowed.contains(Filters.host(tab.page)); }

    private static String kind(WebResourceRequest request) {
        String path = String.valueOf(request.getUrl().getPath()).toLowerCase(Locale.ROOT), accept = "";
        for (Map.Entry<String, String> header : request.getRequestHeaders().entrySet()) if (header.getKey().equalsIgnoreCase("Accept")) accept = header.getValue();
        if (accept.startsWith("image/") || path.matches(".*\\.(png|jpe?g|gif|webp|svg|ico|avif)$")) return "image";
        if (accept.startsWith("text/css") || path.endsWith(".css")) return "stylesheet";
        if (accept.startsWith("text/html")) return "subdocument";
        if (path.matches(".*\\.(woff2?|ttf|otf)$")) return "font";
        if (path.matches(".*\\.(json|xml)$") || !request.getMethod().equals("GET")) return "xmlhttprequest";
        return "script";
    }

    List<Media.Seen> videos(Tab tab) {
        List<Media.Seen> found = new ArrayList<>(), near = new ArrayList<>();
        String page = tab.page.replaceFirst("#.*$", ""), host = Filters.host(page);
        synchronized (seen) {
            for (Media.Seen item : seen) {
                if (item.page.equals(page)) found.add(item);
                else if (!host.isEmpty() && Filters.host(item.page).equals(host)) near.add(item);
            }
        }
        return found.isEmpty() ? near.subList(Math.max(0, near.size() - 6), near.size()) : found;
    }

    private WebResourceResponse own(Uri url) {
        String path = String.valueOf(url.getPath()).substring(1);
        try {
            if (path.matches("news/[0-9a-f]+")) return new WebResourceResponse("image/*", null, new FileInputStream(new File(app.getCacheDir(), path)));
            if (path.matches("home\\.(html|css|js)")) return new WebResourceResponse(path.endsWith("html") ? "text/html" : path.endsWith("css") ? "text/css" : "text/javascript", "utf-8", app.getAssets().open(path));
        } catch (IOException ignored) { }
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not found", null, new ByteArrayInputStream(new byte[0]));
    }

    private final class Client extends WebViewClient {
        private final Tab tab;

        Client(Tab tab) { this.tab = tab; }

        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            String scheme = String.valueOf(url.getScheme());
            if (MainActivity.HOME_HOST.equals(url.getHost())) {
                // Only the home page itself can give the browser orders.
                if (request.isForMainFrame() && tab.home() && url.getEncodedQuery() != null) app.home.action(tab, url);
                return true;
            }
            if (scheme.equals("http") || scheme.equals("https")) {
                if (request.isForMainFrame() && !view.getSettings().getJavaScriptEnabled()) { // leaving reading mode
                    view.getSettings().setJavaScriptEnabled(true);
                    tab.reader = false;
                    view.loadUrl(url.toString());
                    return true;
                }
                return false;
            }
            if (scheme.equals("blob") || scheme.equals("about")) return false; // a file the page made, or an empty frame
            if (request.isForMainFrame() && request.hasGesture() && scheme.matches("mailto|tel|sms|upi|geo|market|whatsapp"))
                try { app.startActivity(new Intent(Intent.ACTION_VIEW, url)); } catch (ActivityNotFoundException error) { app.toast("No app can open this link"); }
            return true;
        }

        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            String url = uri.toString();
            if (MainActivity.HOME_HOST.equals(uri.getHost())) return own(uri);
            if (!url.startsWith("http")) return null;
            if (request.isForMainFrame()) { tab.page = url; tab.blocked = 0; return null; }
            Filters rules = blocking(tab) ? filters : null;
            if (rules != null && rules.blocks(url, tab.page, kind(request))) {
                tab.blocked++;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked", null, new ByteArrayInputStream(new byte[0]));
            }
            String asker = "";
            boolean range = false;
            for (Map.Entry<String, String> header : request.getRequestHeaders().entrySet()) {
                if (header.getKey().equalsIgnoreCase("Range")) range = true;
                if (header.getKey().equalsIgnoreCase("Referer")) asker = header.getValue();
            }
            String kind = Streams.kind(url, range || Streams.looksLikeFile(url));
            if (kind != null && !Streams.ownPlayerOnly(Filters.host(tab.page)) && !Streams.ownPlayerOnly(Filters.host(url))) {
                Media.Seen item = new Media.Seen();
                item.page = tab.page.replaceFirst("#.*$", "");
                item.kind = kind;
                item.url = url;
                item.asker = asker;
                synchronized (seen) {
                    boolean known = false;
                    for (Media.Seen old : seen) known |= old.url.equals(url) && old.page.equals(item.page);
                    if (!known) { seen.add(item); while (seen.size() > 300) seen.remove(0); }
                }
                app.runOnUiThread(app::refresh);
            }
            return null;
        }

        @Override public void onPageStarted(WebView view, String url, Bitmap icon) {
            if (!url.startsWith("data:")) tab.page = url;
            tab.ownPage = false;
            tab.icon = null;
            if (!Filters.host(url).equals(tab.asked)) tab.query = ""; // the search results were left
            app.refresh();
        }

        @Override public void doUpdateVisitedHistory(WebView view, String url, boolean reload) {
            if (url.startsWith("http")) tab.page = url;
            app.refresh();
        }

        @Override public void onPageFinished(WebView view, String url) {
            if (!app.tabs.contains(tab)) return;
            if (tab.home()) app.home.fill(tab);
            else if (url.startsWith("http") && !tab.hidden && !tab.reader) app.store.visit(url, tab.title());
            app.refresh();
        }

        @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            handler.cancel();
            app.toast("Blocked " + Filters.host(error.getUrl()) + ": its security certificate is not valid.");
        }

        @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            int index = app.tabs.indexOf(tab);
            if (index >= 0) app.close(index);
            app.toast("A page stopped working and was closed");
            return true;
        }
    }

    private final class Chrome extends WebChromeClient {
        private final Tab tab;

        Chrome(Tab tab) { this.tab = tab; }

        @Override public void onProgressChanged(WebView view, int value) { app.progress(tab, value); }

        @Override public void onReceivedTitle(WebView view, String title) { app.refresh(); }

        @Override public void onReceivedIcon(WebView view, Bitmap icon) {
            tab.icon = icon;
            if (!tab.hidden && !tab.home()) {
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                Bitmap.createScaledBitmap(icon, 64, 64, true).compress(Bitmap.CompressFormat.PNG, 100, out);
                app.store.keep("icon." + Filters.host(tab.page), Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP));
            }
        }

        @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture, Message message) {
            if (!gesture) { app.toast("Pop-up blocked"); return false; }
            Tab made = app.open("", tab.hidden);
            made.page = "about:blank";
            ((WebView.WebViewTransport) message.obj).setWebView(made.web);
            message.sendToTarget();
            app.refresh();
            return true;
        }

        @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> done, FileChooserParams params) { return app.chooseFile(done, params.createIntent()); }

        @Override public void onShowCustomView(View view, CustomViewCallback done) { app.fullscreen(view, done); }

        @Override public void onHideCustomView() { app.leaveFullscreen(); }

        @Override public void onPermissionRequest(PermissionRequest request) {
            List<String> wants = new ArrayList<>(), needs = new ArrayList<>();
            for (String resource : request.getResources()) {
                if (resource.equals(PermissionRequest.RESOURCE_VIDEO_CAPTURE)) { wants.add("camera"); needs.add(android.Manifest.permission.CAMERA); }
                if (resource.equals(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) { wants.add("microphone"); needs.add(android.Manifest.permission.RECORD_AUDIO); }
            }
            if (wants.isEmpty()) { request.deny(); return; }
            new AlertDialog.Builder(app).setTitle("Site permission").setMessage(request.getOrigin().getHost() + " wants to use your " + String.join(" and ", wants) + ".")
                    .setPositiveButton("Allow", (dialog, which) -> app.allow(needs, ok -> { if (ok) request.grant(request.getResources()); else request.deny(); }))
                    .setNegativeButton("Block", (dialog, which) -> request.deny()).setOnCancelListener(dialog -> request.deny()).show();
        }

        @Override public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
            List<String> needs = List.of(android.Manifest.permission.ACCESS_COARSE_LOCATION, android.Manifest.permission.ACCESS_FINE_LOCATION);
            new AlertDialog.Builder(app).setTitle("Site permission").setMessage(Filters.host(origin) + " wants to know your location.")
                    .setPositiveButton("Allow", (dialog, which) -> app.allow(needs, ok -> callback.invoke(origin, ok, false)))
                    .setNegativeButton("Block", (dialog, which) -> callback.invoke(origin, false, false)).setOnCancelListener(dialog -> callback.invoke(origin, false, false)).show();
        }
    }
}
