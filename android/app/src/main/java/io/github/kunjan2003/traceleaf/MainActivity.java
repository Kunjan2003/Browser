package io.github.kunjan2003.traceleaf;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONException;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

/** A small browser on Android's own web engine, with the same search engines as the desktop app. */
public class MainActivity extends Activity {
    private static final int PICK_FILE = 1;
    private static final Pattern HOST = Pattern.compile("^[^\\s/:?#@]+\\.[^\\s/:?#@]*[^\\s/:?#@\\d.][^\\s/:?#@]*(:\\d+)?([/?#].*)?$");
    private static final Pattern IP = Pattern.compile("^(localhost|\\d{1,3}(\\.\\d{1,3}){3})(:\\d+)?([/?#].*)?$");

    private final List<WebView> tabs = new ArrayList<>();
    private final Set<String> blocked = new HashSet<>();
    private String[][] engines;
    private int current = -1;
    private SharedPreferences store;
    private FrameLayout root, pages;
    private LinearLayout home, shell;
    private EditText address;
    private Button tabsButton, engineButton;
    private ProgressBar progress;
    private View fullscreen;
    private WebChromeClient.CustomViewCallback fullscreenDone;
    private ValueCallback<Uri[]> fileDone;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        store = getSharedPreferences("browser", MODE_PRIVATE);
        try {
            JSONArray list = new JSONArray(asset("engines.json"));
            engines = new String[list.length()][];
            for (int i = 0; i < engines.length; i++) {
                JSONArray row = list.getJSONArray(i);
                engines[i] = new String[] {row.getString(0), row.getString(1), row.getString(2)};
            }
            blocked.addAll(Arrays.asList(asset("blocked.txt").trim().split("\\s+")));
        } catch (IOException | JSONException error) {
            throw new IllegalStateException(error);
        }
        build();
        for (String url : read("session")) open(url);
        if (tabs.isEmpty()) open("");
        else show(Math.max(0, Math.min(store.getInt("current", 0), tabs.size() - 1)));
        visit(getIntent());
    }

    private String asset(String name) throws IOException {
        try (InputStream in = getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] part = new byte[8192];
            for (int size; (size = in.read(part)) > 0; ) out.write(part, 0, size);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    // Interface

    private Button button(String text, String label, View.OnClickListener action) {
        Button button = new Button(this, null, android.R.attr.borderlessButtonStyle);
        button.setText(text);
        button.setAllCaps(false);
        button.setTextColor(Color.rgb(24, 58, 48));
        button.setContentDescription(label);
        button.setMinWidth(dp(48));
        button.setMinimumWidth(dp(48));
        button.setPadding(dp(8), 0, dp(8), 0);
        button.setOnClickListener(action);
        return button;
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private void build() {
        root = new FrameLayout(this);
        shell = new LinearLayout(this);
        shell.setOrientation(LinearLayout.VERTICAL);
        shell.setBackgroundColor(Color.rgb(229, 236, 223));
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        engineButton = button("", "Search engine", v -> chooseEngine());
        bar.addView(engineButton);
        address = new EditText(this);
        address.setSingleLine();
        address.setHint("Search or enter an address");
        address.setTextColor(Color.rgb(24, 58, 48));
        address.setHintTextColor(Color.rgb(80, 102, 90));
        address.setInputType(EditorInfo.TYPE_CLASS_TEXT | EditorInfo.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO);
        address.setSelectAllOnFocus(true);
        address.setOnEditorActionListener((v, action, event) -> { go(address.getText().toString()); return true; });
        bar.addView(address, new LinearLayout.LayoutParams(0, -2, 1));
        tabsButton = button("1", "Tabs", v -> chooseTab());
        bar.addView(tabsButton);
        bar.addView(button("⋮", "Menu", this::menu));
        shell.addView(bar);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        shell.addView(progress, new LinearLayout.LayoutParams(-1, dp(3)));
        pages = new FrameLayout(this);
        shell.addView(pages, new LinearLayout.LayoutParams(-1, 0, 1));
        home = new LinearLayout(this);
        home.setOrientation(LinearLayout.VERTICAL);
        home.setGravity(Gravity.CENTER);
        home.setPadding(dp(32), 0, dp(32), 0);
        home.setBackgroundColor(Color.rgb(245, 245, 234));
        TextView title = new TextView(this);
        title.setText("Your field desk.");
        title.setTextSize(34);
        title.setTypeface(android.graphics.Typeface.SERIF);
        title.setTextColor(Color.rgb(24, 58, 48));
        home.addView(title);
        TextView hint = new TextView(this);
        hint.setText("Search above. Use @yt, @w or another keyword to pick an engine once.");
        hint.setTextColor(Color.rgb(66, 98, 80));
        hint.setPadding(0, dp(12), 0, 0);
        home.addView(hint);
        pages.addView(home, new FrameLayout.LayoutParams(-1, -1));
        root.addView(shell, new FrameLayout.LayoutParams(-1, -1));
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets edge = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                shell.setPadding(edge.left, edge.top, edge.right, edge.bottom);
            }
            return insets;
        });
        if (android.os.Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        setContentView(root);
        engineButton.setText(engine()[0]);
    }

    // Search

    private String[] engine() {
        String name = store.getString("engine", "DuckDuckGo");
        for (String[] engine : engines) if (engine[0].equals(name)) return engine;
        return engines[0];
    }

    private static String fill(String template, String query) {
        return template.replace("%s", Uri.encode(query));
    }

    private String resolve(String text) {
        text = text.trim();
        if (text.startsWith("@")) {
            String[] parts = text.substring(1).split("\\s+", 2);
            if (parts.length == 2)
                for (String[] engine : engines) if (engine[1].equalsIgnoreCase(parts[0])) return fill(engine[2], parts[1]);
        }
        if (text.matches("(?i)^https?://\\S+$")) return text;
        if (IP.matcher(text).matches()) return "http://" + text;
        if (HOST.matcher(text).matches()) return "https://" + text;
        return fill(engine()[2], text);
    }

    private void go(String text) {
        if (text.trim().isEmpty()) return;
        address.clearFocus();
        ((InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(address.getWindowToken(), 0);
        tab().loadUrl(resolve(text));
        home.setVisibility(View.GONE);
    }

    private void chooseEngine() {
        String[] names = new String[engines.length];
        for (int i = 0; i < names.length; i++) names[i] = engines[i][0] + "   @" + engines[i][1];
        new AlertDialog.Builder(this).setTitle("Default search engine").setItems(names, (dialog, which) -> {
            store.edit().putString("engine", engines[which][0]).apply();
            engineButton.setText(engines[which][0]);
        }).show();
    }

    // Tabs

    private WebView tab() { return tabs.get(current); }

    private void open(String url) {
        WebView view = new WebView(this);
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setSupportMultipleWindows(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        view.setWebViewClient(new Pages());
        view.setWebChromeClient(new Chrome());
        view.setDownloadListener((link, agent, disposition, type, length) -> download(link, agent, disposition, type));
        tabs.add(view);
        pages.addView(view, 0, new FrameLayout.LayoutParams(-1, -1));
        show(tabs.size() - 1);
        if (!url.isEmpty()) {
            view.loadUrl(url);
            home.setVisibility(View.GONE);
        }
    }

    private void show(int index) {
        current = index;
        for (int i = 0; i < tabs.size(); i++) {
            tabs.get(i).setVisibility(i == index ? View.VISIBLE : View.GONE);
            if (i == index) tabs.get(i).onResume(); else tabs.get(i).onPause();
        }
        refresh();
    }

    private void close(int index) {
        WebView old = tabs.remove(index);
        pages.removeView(old);
        old.destroy();
        if (tabs.isEmpty()) open("");
        else show(Math.min(index < current ? current - 1 : current, tabs.size() - 1));
    }

    private void refresh() {
        String url = tab().getUrl();
        boolean empty = url == null || url.equals("about:blank");
        home.setVisibility(empty ? View.VISIBLE : View.GONE);
        if (!address.hasFocus()) address.setText(empty ? "" : url);
        tabsButton.setText(String.valueOf(tabs.size()));
    }

    private void chooseTab() {
        String[] names = new String[tabs.size()];
        for (int i = 0; i < names.length; i++) {
            String title = tabs.get(i).getTitle();
            names[i] = (i == current ? "● " : "") + (title == null || title.isEmpty() ? "New tab" : title);
        }
        new AlertDialog.Builder(this).setTitle("Tabs").setItems(names, (dialog, which) -> show(which))
                .setPositiveButton("New tab", (dialog, which) -> open(""))
                .setNegativeButton("Close this tab", (dialog, which) -> close(current)).show();
    }

    // Saved lists: one JSON array for each

    private List<String> read(String name) {
        List<String> found = new ArrayList<>();
        try {
            JSONArray list = new JSONArray(store.getString(name, "[]"));
            for (int i = 0; i < list.length(); i++) found.add(list.getString(i));
        } catch (JSONException ignored) { }
        return found;
    }

    private void write(String name, List<String> values) {
        store.edit().putString(name, new JSONArray(values).toString()).apply();
    }

    private void toggleBookmark() {
        String url = tab().getUrl();
        if (url == null) return;
        List<String> saved = read("bookmarks");
        boolean removed = saved.remove(url);
        if (!removed) saved.add(0, url);
        write("bookmarks", saved);
        toast(removed ? "Bookmark removed" : "Bookmark saved");
    }

    private void pick(String title, String name) {
        List<String> saved = read(name);
        new AlertDialog.Builder(this).setTitle(saved.isEmpty() ? "No " + title.toLowerCase() + " yet" : title)
                .setItems(saved.toArray(new String[0]), (dialog, which) -> go(saved.get(which))).show();
    }

    private void menu(View anchor) {
        PopupMenu menu = new PopupMenu(this, anchor);
        String[] items = {"New tab", "Reload", "Forward", "Bookmark this page", "Bookmarks", "History", "Find in page", "Share page",
                store.getBoolean("block", true) ? "Turn off tracker blocking" : "Turn on tracker blocking", "Desktop site", "Clear browsing data"};
        for (int i = 0; i < items.length; i++) menu.getMenu().add(0, i, i, items[i]);
        menu.setOnMenuItemClickListener(item -> {
            switch (item.getItemId()) {
                case 0: open(""); break;
                case 1: tab().reload(); break;
                case 2: tab().goForward(); break;
                case 3: toggleBookmark(); break;
                case 4: pick("Bookmarks", "bookmarks"); break;
                case 5: pick("History", "history"); break;
                case 6: find(); break;
                case 7:
                    if (tab().getUrl() != null) startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND)
                            .setType("text/plain").putExtra(Intent.EXTRA_TEXT, tab().getUrl()), null));
                    break;
                case 8: store.edit().putBoolean("block", !store.getBoolean("block", true)).apply(); tab().reload(); break;
                case 9:
                    String agent = WebSettings.getDefaultUserAgent(this);
                    WebSettings settings = tab().getSettings();
                    boolean mobile = settings.getUserAgentString().equals(agent);
                    settings.setUserAgentString(mobile ? agent.replaceFirst("\\([^)]*\\)", "(X11; Linux x86_64)").replace(" Mobile", "") : null);
                    tab().reload();
                    break;
                default: clear();
            }
            return true;
        });
        menu.show();
    }

    private void find() {
        EditText text = new EditText(this);
        new AlertDialog.Builder(this).setTitle("Find in page").setView(text)
                .setPositiveButton("Find", (dialog, which) -> tab().findAllAsync(text.getText().toString()))
                .setNeutralButton("Next", (dialog, which) -> tab().findNext(true))
                .setNegativeButton("Clear", (dialog, which) -> tab().clearMatches()).show();
    }

    private void clear() {
        new AlertDialog.Builder(this).setTitle("Clear history, cookies and cache?").setMessage("This signs you out of websites and cannot be undone.")
                .setPositiveButton("Clear", (dialog, which) -> {
                    write("history", new ArrayList<>());
                    CookieManager.getInstance().removeAllCookies(null);
                    WebStorage.getInstance().deleteAllData();
                    tab().clearCache(true);
                    toast("Browsing data cleared");
                }).setNegativeButton("Cancel", null).show();
    }

    private void download(String link, String agent, String disposition, String type) {
        if (!link.startsWith("http")) { toast("This kind of download is not supported"); return; }
        String name = URLUtil.guessFileName(link, disposition, type);
        new AlertDialog.Builder(this).setTitle("Download file?").setMessage(name + "\nfrom " + Uri.parse(link).getHost())
                .setPositiveButton("Download", (dialog, which) -> {
                    DownloadManager.Request request = new DownloadManager.Request(Uri.parse(link)).setMimeType(type)
                            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                            .addRequestHeader("User-Agent", agent);
                    String cookies = CookieManager.getInstance().getCookie(link);
                    if (cookies != null) request.addRequestHeader("Cookie", cookies);
                    if (android.os.Build.VERSION.SDK_INT >= 29) request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
                    else request.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);
                    ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(request);
                    toast("Downloading " + name);
                }).setNegativeButton("Cancel", null).show();
    }

    private void toast(String text) { Toast.makeText(this, text, Toast.LENGTH_SHORT).show(); }

    // Page events

    private class Pages extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            String scheme = String.valueOf(url.getScheme());
            if (scheme.equals("http") || scheme.equals("https")) return false;
            if (request.hasGesture() && (scheme.equals("mailto") || scheme.equals("tel") || scheme.equals("upi"))) {
                try { startActivity(new Intent(Intent.ACTION_VIEW, url)); } catch (android.content.ActivityNotFoundException error) { toast("No app can open this link"); }
            }
            return true;
        }

        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            String host = request.getUrl().getHost();
            if (request.isForMainFrame() || host == null || !store.getBoolean("block", true)) return null;
            for (String part = host; part.contains("."); part = part.substring(part.indexOf('.') + 1))
                if (blocked.contains(part)) return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked", null, new ByteArrayInputStream(new byte[0]));
            return null;
        }

        @Override public void onPageStarted(WebView view, String url, Bitmap icon) { if (view == tab()) refresh(); }

        @Override public void onPageFinished(WebView view, String url) {
            if (tabs.contains(view) && view == tab()) refresh();
            if (url.startsWith("http")) {
                List<String> history = read("history");
                history.remove(url);
                history.add(0, url);
                write("history", history.subList(0, Math.min(300, history.size())));
            }
        }

        @Override public boolean onRenderProcessGone(WebView view, android.webkit.RenderProcessGoneDetail detail) {
            int index = tabs.indexOf(view);
            if (index >= 0) close(index);
            toast("A page stopped working and was closed");
            return true;
        }
    }

    private class Chrome extends WebChromeClient {
        @Override public void onProgressChanged(WebView view, int value) {
            if (view == tab()) { progress.setProgress(value); progress.setVisibility(value < 100 ? View.VISIBLE : View.INVISIBLE); }
        }

        @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture, android.os.Message message) {
            if (!gesture) return false;
            open("");
            ((WebView.WebViewTransport) message.obj).setWebView(tab());
            message.sendToTarget();
            home.setVisibility(View.GONE);
            return true;
        }

        @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> done, FileChooserParams params) {
            if (fileDone != null) fileDone.onReceiveValue(null);
            fileDone = done;
            try { startActivityForResult(params.createIntent(), PICK_FILE); }
            catch (android.content.ActivityNotFoundException error) { fileDone = null; return false; }
            return true;
        }

        @Override public void onShowCustomView(View view, CustomViewCallback done) {
            fullscreen = view;
            fullscreenDone = done;
            view.setBackgroundColor(Color.BLACK);
            root.addView(view, new FrameLayout.LayoutParams(-1, -1));
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                WindowInsetsController bars = getWindow().getInsetsController();
                bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                bars.hide(WindowInsets.Type.systemBars());
            }
        }

        @Override public void onHideCustomView() {
            if (fullscreen == null) return;
            root.removeView(fullscreen);
            fullscreen = null;
            fullscreenDone.onCustomViewHidden();
            if (android.os.Build.VERSION.SDK_INT >= 30) getWindow().getInsetsController().show(WindowInsets.Type.systemBars());
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        if (request == PICK_FILE && fileDone != null) {
            fileDone.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileDone = null;
        }
    }

    // Life cycle

    private void visit(Intent intent) {
        Uri url = intent == null || !Intent.ACTION_VIEW.equals(intent.getAction()) ? null : intent.getData();
        if (url != null && ("http".equals(url.getScheme()) || "https".equals(url.getScheme()))) {
            if (tab().getUrl() == null) go(url.toString()); else open(url.toString());
        }
    }

    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); visit(intent); }

    @Override protected void onPause() {
        super.onPause();
        List<String> urls = new ArrayList<>();
        for (WebView view : tabs) if (view.getUrl() != null) urls.add(view.getUrl());
        write("session", urls);
        store.edit().putInt("current", current).apply();
        CookieManager.getInstance().flush();
    }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() {
        if (fullscreen != null) tab().getWebChromeClient().onHideCustomView();
        else if (tab().canGoBack()) tab().goBack();
        else if (tabs.size() > 1) close(current);
        else super.onBackPressed();
    }
}
