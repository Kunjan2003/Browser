package io.github.kunjan2003.traceleaf;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.widget.ArrayAdapter;
import android.widget.AutoCompleteTextView;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.Filter;
import android.widget.FrameLayout;
import android.widget.GridLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.webkit.Profile;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.github.kunjan2003.traceleaf.core.Address;
import io.github.kunjan2003.traceleaf.core.Filters;
import io.github.kunjan2003.traceleaf.core.Streams;
import io.github.kunjan2003.traceleaf.core.Transfer;

/** The window: address bar, tabs, menu and pages. It shares its home page, page scripts and lists with the desktop app. */
public class MainActivity extends Activity {
    interface Done<T> { void got(T result, Exception error); }
    interface Given<T> { void got(T value); }

    static final String HOME_HOST = "home.traceleaf.invalid", HOME = "https://" + HOME_HOST + "/home.html";
    private static final int ALLOW = 2, FILE = 3, PAGE_FILE = 4;

    final List<Tab> tabs = new ArrayList<>();
    final Set<String> allowed = new HashSet<>(); // sites where ads are let through until the app closes
    Store store;
    HomePage home;
    Panels panels;
    private Pages pages;
    private Trail trail;
    private AiPanel ai;
    private Tab side;                            // the second page of a split view
    private int current = -1;
    private final List<String[]> closed = new ArrayList<>();
    private final ExecutorService workers = Executors.newCachedThreadPool();
    private final Handler handler = new Handler(Looper.getMainLooper());

    private FrameLayout root;
    private LinearLayout shell, top, bottom, area, marks, findBar;
    private HorizontalScrollView markScroll;
    private AutoCompleteTextView address;
    private TextView engineButton, tabsButton;
    private ImageButton reload, video, star, back, forward;
    private ProgressBar progress;
    private View screenView;
    private WebChromeClient.CustomViewCallback screenDone;
    private boolean bare;                        // full screen without bars
    private Tab played;
    private ValueCallback<Uri[]> pageFile;
    private Given<Uri> fileThen;
    private Given<Boolean> allowThen;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        store = Store.get(this);
        for (String host : store.text("allowed", "").split(" ")) if (!host.isEmpty()) allowed.add(host);
        if (Pages.canHide()) try { ProfileStore.getInstance().deleteProfile("private"); } catch (IllegalStateException ignored) { } // left by a crash
        pages = new Pages(this);
        home = new HomePage(this);
        panels = new Panels(this);
        trail = new Trail(this);
        build();
        panels.loadFilters();
        if (store.on("restore", true)) restore();
        if (tabs.isEmpty()) open(HOME, false);
        else show(Math.max(0, Math.min(store.prefs.getInt("current", 0), tabs.size() - 1)));
        visit(getIntent());
        handler.postDelayed(() -> { if (!isDestroyed()) panels.daily(); }, 5000);
        handler.postDelayed(new Runnable() {
            @Override public void run() { if (isDestroyed()) return; panels.syncNow(true); handler.postDelayed(this, 300000); }
        }, 300000);
    }

    String version() {
        try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionName; } catch (PackageManager.NameNotFoundException error) { return "0.0.0"; }
    }

    /** Do slow work in the background, then hand the result back on the main thread. */
    <T> void work(Callable<T> task, Done<T> done) {
        workers.execute(() -> {
            T result = null;
            Exception error = null;
            try { result = task.call(); }
            catch (Exception problem) { error = problem; }
            catch (OutOfMemoryError problem) { error = new IOException("There is not enough memory for this."); }
            T got = result;
            Exception failed = error;
            handler.post(() -> { if (!isDestroyed()) done.got(got, failed); });
        });
    }

    void toast(String text) { Toast.makeText(this, text, Toast.LENGTH_LONG).show(); }

    // Interface

    private int dp(float value) { return Look.dp(this, value); }

    private void build() {
        root = new FrameLayout(this);
        shell = new LinearLayout(this);
        shell.setOrientation(LinearLayout.VERTICAL);
        shell.setBackgroundColor(Look.BAR);
        top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(dp(8), dp(6), dp(4), dp(6));
        LinearLayout field = new LinearLayout(this);
        field.setGravity(Gravity.CENTER_VERTICAL);
        field.setBackground(Look.round(Look.FIELD, dp(22)));
        engineButton = Look.text(this, "", 13, Look.GREEN);
        engineButton.setTypeface(Typeface.DEFAULT_BOLD);
        engineButton.setSingleLine();
        engineButton.setMaxWidth(dp(118));
        engineButton.setEllipsize(android.text.TextUtils.TruncateAt.END);
        engineButton.setGravity(Gravity.CENTER);
        engineButton.setPadding(dp(14), 0, dp(8), 0);
        engineButton.setContentDescription("Search engine");
        engineButton.setOnClickListener(view -> chooseEngine());
        field.addView(engineButton, new LinearLayout.LayoutParams(-2, dp(44)));
        address = new AutoCompleteTextView(this);
        address.setSingleLine();
        address.setHint("Search or enter an address");
        address.setTextSize(15);
        address.setTextColor(Look.INK);
        address.setHintTextColor(Look.SOFT);
        address.setBackground(null);
        address.setPadding(0, 0, 0, 0);
        address.setInputType(EditorInfo.TYPE_CLASS_TEXT | EditorInfo.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        address.setSelectAllOnFocus(true);
        address.setThreshold(1);
        address.setAdapter(new Suggestions());
        address.setOnItemClickListener((list, view, at, id) -> go(tab(), address.getText().toString()));
        address.setOnEditorActionListener((view, action, event) -> { go(tab(), address.getText().toString()); return true; });
        address.setOnFocusChangeListener((view, on) -> {
            if (on && !tab().home()) { address.setText(tab().page); address.selectAll(); } else if (!on) refresh();
        });
        field.addView(address, new LinearLayout.LayoutParams(0, dp(44), 1));
        video = Look.button(this, "video", "Play in Traceleaf player", view -> playVideo());
        video.setImageDrawable(Look.icon(this, "video", Look.GREEN));
        field.addView(video);
        reload = Look.button(this, "reload", "Reload", view -> { if (tab().web.getProgress() < 100) tab().web.stopLoading(); else tab().web.reload(); });
        field.addView(reload);
        top.addView(field, new LinearLayout.LayoutParams(0, -2, 1));
        shell.addView(top);
        marks = new LinearLayout(this);
        markScroll = new HorizontalScrollView(this);
        markScroll.setHorizontalScrollBarEnabled(false);
        markScroll.addView(marks);
        shell.addView(markScroll);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        shell.addView(progress, new LinearLayout.LayoutParams(-1, dp(3)));
        area = new LinearLayout(this);
        area.setBackgroundColor(Look.LINE);
        shell.addView(area, new LinearLayout.LayoutParams(-1, 0, 5));
        ai = new AiPanel(this);
        shell.addView(ai, new LinearLayout.LayoutParams(-1, 0, 5));
        buildFind();
        bottom = new LinearLayout(this);
        back = tool("back", "Back", view -> tab().web.goBack());
        forward = tool("forward", "Forward", view -> tab().web.goForward());
        tool("home", "Home", view -> load(tab(), HOME));
        star = tool("bookmarks", "Bookmark this page", view -> bookmark());
        tabsButton = Look.text(this, "1", 13, Look.INK);
        tabsButton.setTypeface(Typeface.DEFAULT_BOLD);
        tabsButton.setGravity(Gravity.CENTER);
        tabsButton.setContentDescription("Tabs");
        tabsButton.setOnClickListener(view -> chooseTab());
        android.graphics.drawable.GradientDrawable box = Look.round(Color.TRANSPARENT, dp(6));
        box.setStroke(dp(2), Look.INK);
        tabsButton.setBackground(box);
        FrameLayout count = new FrameLayout(this);
        count.addView(tabsButton, new FrameLayout.LayoutParams(dp(26), dp(24), Gravity.CENTER));
        count.setOnClickListener(view -> chooseTab());
        bottom.addView(count, new LinearLayout.LayoutParams(0, dp(50), 1));
        tool("menu", "Menu", view -> menu());
        shell.addView(bottom);
        root.addView(shell, new FrameLayout.LayoutParams(-1, -1));
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets edge = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                shell.setPadding(edge.left, edge.top, edge.right, edge.bottom);
                bottom.setVisibility(bare || insets.isVisible(WindowInsets.Type.ime()) ? View.GONE : View.VISIBLE);
            }
            return insets;
        });
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        setContentView(root);
        layOut();
        showMarks();
    }

    private ImageButton tool(String icon, String label, View.OnClickListener action) {
        ImageButton button = Look.button(this, icon, label, action);
        bottom.addView(button, new LinearLayout.LayoutParams(0, dp(50), 1));
        return button;
    }

    private void buildFind() {
        findBar = new LinearLayout(this);
        findBar.setGravity(Gravity.CENTER_VERTICAL);
        EditText words = new EditText(this);
        words.setHint("Find in page");
        words.setSingleLine();
        words.setTextColor(Look.INK);
        words.setHintTextColor(Look.SOFT);
        words.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) { }
            @Override public void afterTextChanged(Editable text) { tab().web.findAllAsync(text.toString()); }
        });
        findBar.addView(words, new LinearLayout.LayoutParams(0, -2, 1));
        TextView count = Look.text(this, "", 13, Look.SOFT);
        count.setTag("count");
        findBar.addView(count);
        findBar.addView(Look.button(this, "back", "Previous match", view -> tab().web.findNext(false)));
        findBar.addView(Look.button(this, "forward", "Next match", view -> tab().web.findNext(true)));
        findBar.addView(Look.button(this, "close", "Close find", view -> closeFind()));
        findBar.setVisibility(View.GONE);
        shell.addView(findBar);
    }

    private void find() {
        findBar.setVisibility(View.VISIBLE);
        TextView count = findBar.findViewWithTag("count");
        tab().web.setFindListener((at, all, done) -> count.setText(all == 0 ? "0" : (at + 1) + "/" + all));
        findBar.getChildAt(0).requestFocus();
        ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(findBar.getChildAt(0), 0);
    }

    private void closeFind() {
        tab().web.clearMatches();
        findBar.setVisibility(View.GONE);
        hideKeyboard();
    }

    private void hideKeyboard() {
        address.clearFocus();
        ((InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(root.getWindowToken(), 0);
    }

    void showMarks() {
        marks.removeAllViews();
        int shown = 0;
        for (JSONArray row : Store.rows(store.list("bookmarks"))) {
            String url = row.optString(0), title = row.optString(1).isEmpty() ? Filters.host(url) : row.optString(1);
            if (!url.startsWith("http") || shown++ >= 12) continue;
            TextView mark = Look.text(this, title.length() > 21 ? title.substring(0, 20) + "…" : title, 13, Look.INK);
            mark.setPadding(dp(12), dp(6), dp(12), dp(8));
            mark.setOnClickListener(view -> load(tab(), url));
            marks.addView(mark);
        }
        markScroll.setVisibility(shown > 0 && !bare && store.on("marks", true) ? View.VISIBLE : View.GONE);
    }

    void progress(Tab tab, int value) {
        if (tab != tab()) return;
        progress.setProgress(value);
        progress.setVisibility(value < 100 ? View.VISIBLE : View.INVISIBLE);
        reload.setImageDrawable(Look.icon(this, value < 100 ? "stop" : "reload", Look.INK));
        reload.setContentDescription(value < 100 ? "Stop" : "Reload");
    }

    void refresh() {
        if (current < 0 || current >= tabs.size()) return;
        Tab tab = tab();
        if (!address.hasFocus()) address.setText(tab.home() ? "" : tab.page.replaceFirst("^https://(www\\.)?", "").replaceFirst("/$", ""), false);
        engineButton.setText(store.engine()[0]);
        tabsButton.setText(String.valueOf(tabs.size()));
        back.setAlpha(tab.web.canGoBack() ? 1 : 0.35f);
        forward.setAlpha(tab.web.canGoForward() ? 1 : 0.35f);
        boolean marked = store.marked(tab.page);
        star.setImageDrawable(Look.icon(this, "bookmarks", marked ? Look.WARN : Look.INK));
        star.setContentDescription(marked ? "Remove bookmark" : "Bookmark this page");
        video.setVisibility(!tab.home() && !pages.videos(tab).isEmpty() ? View.VISIBLE : View.GONE);
        int colour = tab.hidden ? 0xFFD9CFEA : Look.BAR;
        shell.setBackgroundColor(colour);
        if (Build.VERSION.SDK_INT >= 30) getWindow().getInsetsController().setSystemBarsAppearance(24, 24); // dark icons on the light bars
        else { getWindow().setStatusBarColor(Look.GREEN); getWindow().setNavigationBarColor(Look.INK); }
    }

    /** Addresses from bookmarks and history only: nothing is sent while typing. */
    private final class Suggestions extends ArrayAdapter<String> {
        Suggestions() { super(MainActivity.this, android.R.layout.simple_list_item_1); }

        @Override public View getView(int at, View old, ViewGroup parent) {
            TextView view = (TextView) super.getView(at, old, parent);
            view.setSingleLine();
            view.setTextSize(14);
            return view;
        }

        @Override public Filter getFilter() {
            return new Filter() {
                @Override protected FilterResults performFiltering(CharSequence typed) {
                    Set<String> found = new LinkedHashSet<>();
                    String text = typed == null ? "" : typed.toString().toLowerCase(Locale.ROOT).trim();
                    if (!text.isEmpty() && !text.startsWith("@"))
                        for (String list : new String[] {"bookmarks", "history"})
                            for (JSONArray row : Store.rows(store.list(list))) {
                                boolean all = found.size() < 8;
                                for (String word : text.split("\\s+")) all &= (row.optString(0) + " " + row.optString(1)).toLowerCase(Locale.ROOT).contains(word);
                                if (all) found.add(row.optString(0));
                            }
                    FilterResults results = new FilterResults();
                    results.values = new ArrayList<>(found);
                    results.count = found.size();
                    return results;
                }

                @SuppressWarnings("unchecked")
                @Override protected void publishResults(CharSequence typed, FilterResults results) {
                    clear();
                    if (results.values != null) addAll((List<String>) results.values);
                    if (results.count > 0) notifyDataSetChanged(); else notifyDataSetInvalidated();
                }
            };
        }
    }

    // Search

    void go(Tab tab, String text) {
        if (text.trim().isEmpty()) return;
        hideKeyboard();
        String[] target = Address.resolve(text, store.engines(), store.engine());
        if (target == null) { toast("This kind of address cannot be opened."); return; }
        load(tab, target[0]);
        tab.query = target[1];
    }

    void load(Tab tab, String url) {
        tab.query = "";
        tab.asked = Filters.host(url);
        tab.pending = null;
        if (tab.reader) { tab.reader = false; tab.web.getSettings().setJavaScriptEnabled(true); }
        tab.page = url;
        tab.web.loadUrl(url);
        refresh();
    }

    /** The words being typed, or those of the search on screen. */
    private String query() {
        String typed = address.getText().toString().trim();
        if (!address.hasFocus() || typed.isEmpty() || typed.equals(tab().page)) return tab().query;
        String[] target = Address.resolve(typed, store.engines(), store.engine());
        return target == null ? "" : target[1];
    }

    void chooseEngine() {
        String query = query();
        Sheet sheet = new Sheet(this, "Search engine");
        String group = "";
        for (String[] engine : store.engines()) {
            if (!engine[3].equals(group)) sheet.heading(engine[3].equals("AI") ? "AI search" : engine[3].equals("Sites") ? "Search one site" : engine[3].equals("Mine") ? "Your engines" : engine[3]);
            group = engine[3];
            sheet.row(null, engine[0] + "   @" + engine[1], null, false, () -> {
                store.keep("engine", engine[0]);
                store.changed("setting", "engine", false, null);
                refresh();
                home.fill();
                if (!query.isEmpty()) { load(tab(), Address.search(engine[2], query)); tab().query = query; hideKeyboard(); }
            });
        }
        sheet.heading("More");
        sheet.row("search", "Compare in Google, Bing, DuckDuckGo and Brave", "Opens one tab for each", false, () -> compare(query));
        sheet.row("plus", "Add your own engine", null, false, panels::addEngine);
        sheet.show();
    }

    private JSONArray shared(String name) {
        try { return new JSONObject(store.asset("home.json")).getJSONArray(name); } catch (JSONException error) { throw new IllegalStateException(error); }
    }

    private void compare(String query) {
        if (query.isEmpty()) { toast("Type a search first, then compare it."); return; }
        hideKeyboard();
        String names = shared("compare").toString();
        boolean hidden = tab().hidden;
        for (String[] engine : store.engines()) if (names.contains("\"" + engine[0] + "\"")) open(Address.search(engine[2], query), hidden).query = query;
    }

    // Tabs

    Tab tab() { return tabs.get(current); }

    private Tab add(boolean hidden) {
        Tab tab = pages.make(hidden);
        tabs.add(tab);
        area.addView(tab.web);
        tab.web.setVisibility(View.GONE);
        tab.web.setOnTouchListener((view, event) -> {
            if (event.getAction() == MotionEvent.ACTION_DOWN && side != null && tab != tab()) show(tabs.indexOf(tab)); // the touched half becomes the current page
            return false;
        });
        return tab;
    }

    /** Open a tab and show it. An empty address leaves it for a page that opened its own window. */
    Tab open(String url, boolean hidden) {
        if (hidden && !Pages.canHide()) { toast("Private tabs need a newer version of Android System WebView. Update it in the Play Store."); return tab(); }
        Tab tab = add(hidden);
        if (current >= 0 && !url.equals(HOME)) tab.group = hidden ? null : tab().group;
        tab.page = url;
        show(tabs.size() - 1);
        if (!url.isEmpty()) load(tab, url);
        return tab;
    }

    void show(int index) {
        Tab before = current >= 0 && current < tabs.size() ? tab() : null, now = tabs.get(index);
        if (side == now) side = before == now ? null : before; // both halves stay on screen
        else if (side != null && before != side) side = null;
        current = index;
        layOut();
        if (now.pending != null) { String url = now.pending; load(now, url); }
        if (findBar.getVisibility() == View.VISIBLE) closeFind();
        address.clearFocus();
        progress(now, now.web.getProgress());
        refresh();
    }

    /** Show the current page, and beside or below it the second page of a split view. */
    private void layOut() {
        boolean wide = getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE;
        area.setOrientation(wide ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        for (int i = 0; i < tabs.size(); i++) {
            Tab tab = tabs.get(i);
            boolean seen = i == current || tab == side;
            LinearLayout.LayoutParams place = wide ? new LinearLayout.LayoutParams(0, -1, 1) : new LinearLayout.LayoutParams(-1, 0, 1);
            if (side != null) place.setMargins(dp(1), dp(1), dp(1), dp(1));
            tab.web.setLayoutParams(place);
            tab.web.setVisibility(seen ? View.VISIBLE : View.GONE);
            if (seen) tab.web.onResume(); else tab.web.onPause();
        }
    }

    void split(String url) {
        Tab first = tab();
        Tab second = open(url, first.hidden);
        if (second == first) return;
        side = first;
        layOut();
    }

    void close(int index) {
        Tab old = tabs.get(index), now = current < tabs.size() ? tab() : null;
        if (!old.hidden && !old.home()) closed.add(0, new String[] {old.page, old.group});
        if (side == old || now == old) side = null;
        tabs.remove(index);
        area.removeView(old.web);
        if (old.hidden) old.web.clearCache(true);
        old.web.destroy();
        boolean last = old.hidden;
        for (Tab tab : tabs) last &= !tab.hidden;
        if (last) forgetPrivate();
        if (tabs.isEmpty()) { current = -1; open(HOME, false); return; }
        current = now == old || now == null ? Math.min(index, tabs.size() - 1) : tabs.indexOf(now);
        show(current);
    }

    private void forgetPrivate() {
        Profile profile = ProfileStore.getInstance().getOrCreateProfile("private");
        profile.getCookieManager().removeAllCookies(null);
        profile.getWebStorage().deleteAllData();
        profile.getGeolocationPermissions().clearAll();
    }

    private void reopen() {
        if (closed.isEmpty()) { toast("No closed tab to reopen"); return; }
        String[] last = closed.remove(0);
        open(last[0], false).group = last[1];
    }

    private void chooseTab() {
        Sheet sheet = new Sheet(this, tabs.size() == 1 ? "1 tab" : tabs.size() + " tabs");
        JSONObject groups = store.object("groups");
        List<String> named = new ArrayList<>();
        named.add(null);
        for (Iterator<String> names = groups.keys(); names.hasNext(); ) named.add(names.next());
        for (String group : named) {
            int count = 0;
            for (Tab tab : tabs) if (java.util.Objects.equals(tab.group, group)) count++;
            JSONObject look = group == null ? null : groups.optJSONObject(group);
            boolean shut = look != null && look.optBoolean("collapsed");
            if (group != null && count > 0) sheet.row(null, look.optString("colour") + " " + group + " (" + count + ")", shut ? "Tap to open the group" : "Tap to close the group", false, () -> {
                try { look.put("collapsed", !shut); } catch (JSONException ignored) { }
                store.put("groups", groups);
                chooseTab();
            });
            for (int i = 0; i < tabs.size() && !shut; i++) {
                Tab tab = tabs.get(i);
                if (!java.util.Objects.equals(tab.group, group)) continue;
                LinearLayout row = sheet.row(tab.hidden ? "private" : tab.home() ? "home" : "tabs", (i == current ? "● " : "") + tab.title(), tab.home() ? "" : Filters.host(tab.page), false, () -> show(tabs.indexOf(tab)));
                sheet.side(row, "menu", "Options for " + tab.title(), () -> { sheet.close(); tabMenu(tab); });
                sheet.side(row, "close", "Close " + tab.title(), () -> { close(tabs.indexOf(tab)); sheet.close(); chooseTab(); });
            }
        }
        sheet.button("New tab", () -> { sheet.close(); open(HOME, false); });
        sheet.quiet("New private tab", () -> { sheet.close(); open(HOME, true); });
        if (!closed.isEmpty()) sheet.quiet("Reopen closed tab", () -> { sheet.close(); reopen(); });
        sheet.show();
    }

    private void tabMenu(Tab tab) {
        Sheet sheet = new Sheet(this, tab.title());
        sheet.row("reload", "Reload", null, false, () -> tab.web.reload());
        sheet.row("tabs", "Duplicate", null, false, () -> open(tab.page, tab.hidden));
        if (tab != tab()) sheet.row("split", "Show beside this page", null, false, () -> { side = tab; if (tab.pending != null) load(tab, tab.pending); layOut(); });
        if (WebViewFeature.isFeatureSupported(WebViewFeature.MUTE_AUDIO)) sheet.row(tab.muted ? "sound" : "mute", tab.muted ? "Unmute" : "Mute", null, false, () -> {
            tab.muted = !tab.muted;
            WebViewCompat.setAudioMuted(tab.web, tab.muted);
        });
        sheet.row("close", "Close other tabs", null, false, () -> { for (int i = tabs.size() - 1; i >= 0; i--) if (tabs.get(i) != tab) close(i); });
        JSONObject groups = store.object("groups");
        sheet.heading("Tab group");
        for (Iterator<String> names = groups.keys(); names.hasNext(); ) {
            String name = names.next();
            sheet.row(null, groups.optJSONObject(name).optString("colour") + " " + name, null, false, () -> tab.group = name);
        }
        sheet.row("plus", "New group", null, false, () -> prompt("New tab group", "Group name", "", false, text -> {
            String name = text.trim().substring(0, Math.min(24, text.trim().length()));
            if (name.isEmpty()) return;
            JSONArray colours = shared("groups");
            try { if (!groups.has(name)) groups.put(name, new JSONObject().put("colour", colours.getString(groups.length() % colours.length())).put("collapsed", false)); } catch (JSONException ignored) { }
            store.put("groups", groups);
            tab.group = name;
        }));
        if (tab.group != null) sheet.row("close", "Remove from group", null, false, () -> tab.group = null);
        sheet.show();
    }

    // Bookmarks and history

    private void bookmark() {
        Tab tab = tab();
        if (tab.home()) { toast("Open a page first."); return; }
        boolean had = store.marked(tab.page);
        store.mark(tab.page, tab.title(), had, null);
        showMarks();
        refresh();
        toast(had ? "Bookmark removed" : "Bookmark saved");
    }

    private void list(String name, String filter) {
        boolean past = name.equals("history");
        Sheet sheet = new Sheet(this, past ? "History" : "Bookmarks");
        List<JSONArray> rows = Store.rows(store.list(name));
        sheet.row("search", filter.isEmpty() ? "Search " + name : "Results for “" + filter + "”", null, false, () -> prompt("Search " + name, "Words to look for", filter, false, text -> list(name, text.trim())));
        int shown = 0;
        for (JSONArray row : rows) {
            String url = row.optString(0), title = row.optString(1);
            if (!(url + " " + title).toLowerCase(Locale.ROOT).contains(filter.toLowerCase(Locale.ROOT)) || ++shown > 200) continue;
            LinearLayout line = sheet.row(past ? "history" : "bookmarks", title.isEmpty() ? url : title, url, false, () -> { if (tab().home()) load(tab(), url); else open(url, false); });
            sheet.side(line, "close", "Remove " + title, () -> {
                if (past) store.forget(url); else { store.mark(url, title, true, null); showMarks(); refresh(); }
                sheet.body.removeView(line);
            });
        }
        if (shown == 0) sheet.note(past ? "No history here." : "No bookmarks here yet. Tap the star below a page to save it.");
        if (past) sheet.quiet("Clear browsing data", () -> { sheet.close(); clear(); });
        else {
            sheet.quiet("Import bookmarks", () -> { sheet.close(); panels.importBookmarks(); });
            sheet.quiet("Export bookmarks", () -> { sheet.close(); panels.exportBookmarks(); });
        }
        sheet.show();
    }

    private void clear() {
        Sheet sheet = new Sheet(this, "Clear browsing data");
        sheet.note("This cannot be undone. Clearing cookies signs you out of websites.");
        CheckBox past = sheet.check("Browsing history", true, null), cookies = sheet.check("Cookies and site data", false, null), cache = sheet.check("Cached images and files", true, null);
        sheet.button("Clear", () -> {
            if (past.isChecked()) {
                store.put("history", new JSONArray());
                closed.clear();
                pages.seen.clear();
                for (Tab tab : tabs) tab.web.clearHistory();
                home.fill();
            }
            if (cookies.isChecked()) { CookieManager.getInstance().removeAllCookies(null); WebStorage.getInstance().deleteAllData(); }
            if (cache.isChecked()) tab().web.clearCache(true);
            sheet.close();
            toast("Browsing data cleared");
        });
        sheet.show();
    }

    // Menu

    private void menu() {
        Sheet sheet = new Sheet(this, null);
        GridLayout grid = new GridLayout(this);
        grid.setColumnCount(4);
        Tab tab = tab();
        item(sheet, grid, "plus", "New tab", () -> open(HOME, false));
        item(sheet, grid, "private", "Private tab", () -> open(HOME, true));
        item(sheet, grid, "undo", "Reopen tab", this::reopen);
        item(sheet, grid, "tabs", "Other devices", panels::otherTabs);
        item(sheet, grid, "bookmarks", "Bookmarks", () -> list("bookmarks", ""));
        item(sheet, grid, "history", "History", () -> list("history", ""));
        item(sheet, grid, "download", "Downloads", this::downloads);
        item(sheet, grid, "key", "Passwords", panels::passwords);
        item(sheet, grid, "find", "Find in page", this::find);
        item(sheet, grid, "text", "Text size", this::textSize);
        item(sheet, grid, "reader", "Reading mode", this::reader);
        item(sheet, grid, "pdf", "Save as PDF", this::pdf);
        item(sheet, grid, "ai", "AI assistant", this::showAi);
        item(sheet, grid, "split", side == null ? "Split view" : "Close split", () -> { if (side == null) splitMenu(); else { side = null; layOut(); } });
        item(sheet, grid, "video", "Play video", this::playVideo);
        item(sheet, grid, "lock", "Fill login", panels::fill);
        item(sheet, grid, "share", "Share page", this::share);
        item(sheet, grid, "desktop", "Desktop site", this::desktop);
        item(sheet, grid, "trail", "Evidence trail", trail::show);
        item(sheet, grid, "sync", "Sync", panels::sync);
        sheet.body.addView(grid);
        String host = Filters.host(tab.page);
        if (!tab.home() && store.on("block", true)) sheet.check("Block ads on " + host + " (" + tab.blocked + " blocked)", !allowed.contains(host), on -> {
            if (on) allowed.remove(host); else allowed.add(host);
            store.keep("allowed", String.join(" ", allowed));
            sheet.close();
            tab.web.reload();
        });
        sheet.row("full", "Full screen", null, false, () -> bare(true));
        sheet.row("shield", "Update ad-block lists", null, false, () -> panels.updateFilters(false));
        sheet.row("reload", "Check for updates", null, false, () -> panels.checkUpdates(false));
        sheet.row("share", "Open this page in your other browser", null, false, this::outside);
        sheet.row("stop", "Clear browsing data", null, false, this::clear);
        sheet.row("settings", "Settings", null, false, panels::settings);
        sheet.show();
    }

    private void item(Sheet sheet, GridLayout grid, String icon, String label, Runnable action) {
        LinearLayout item = new LinearLayout(this);
        item.setOrientation(LinearLayout.VERTICAL);
        item.setGravity(Gravity.CENTER_HORIZONTAL);
        item.setPadding(0, dp(10), 0, dp(10));
        ImageView picture = new ImageView(this);
        picture.setImageDrawable(Look.icon(this, icon, Look.GREEN));
        item.addView(picture, new LinearLayout.LayoutParams(dp(28), dp(28)));
        TextView name = Look.text(this, label, 12, Look.INK);
        name.setGravity(Gravity.CENTER);
        name.setPadding(0, dp(4), 0, 0);
        name.setLines(1);
        item.addView(name);
        item.setBackgroundResource(android.R.drawable.list_selector_background);
        item.setOnClickListener(view -> { sheet.close(); action.run(); });
        GridLayout.LayoutParams place = new GridLayout.LayoutParams(GridLayout.spec(GridLayout.UNDEFINED), GridLayout.spec(GridLayout.UNDEFINED, 1f));
        place.width = 0;
        grid.addView(item, place);
    }

    private void splitMenu() {
        Sheet sheet = new Sheet(this, "Split view");
        for (Tab tab : tabs) if (tab != tab()) sheet.row("tabs", tab.title(), Filters.host(tab.home() ? "" : tab.page), false, () -> { side = tab; if (tab.pending != null) load(tab, tab.pending); layOut(); });
        sheet.row("plus", "New page beside this one", null, false, () -> split(HOME));
        sheet.heading("AI assistant beside this page");
        for (JSONArray row : Store.rows(shared("assistants"))) sheet.row("ai", row.optString(0), null, false, () -> split(row.optString(1)));
        sheet.show();
    }

    void showAi() { ai.refresh(); ai.setVisibility(View.VISIBLE); }

    private void textSize() {
        Sheet sheet = new Sheet(this, "Text size");
        for (int size : new int[] {75, 90, 100, 110, 125, 150, 175, 200}) sheet.row("text", size + "%" + (size == store.prefs.getInt("zoom", 100) ? "  ✓" : ""), null, false, () -> {
            store.prefs.edit().putInt("zoom", size).apply();
            for (Tab tab : tabs) tab.web.getSettings().setTextZoom(size);
        });
        sheet.show();
    }

    private void share() {
        if (tab().home()) { toast("Open a page first."); return; }
        startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, tab().page), null));
    }

    private void outside() {
        if (tab().home()) { toast("Open a page first."); return; }
        Intent open = Intent.createChooser(new Intent(Intent.ACTION_VIEW, Uri.parse(tab().page)), null);
        open.putExtra(Intent.EXTRA_EXCLUDE_COMPONENTS, new android.content.ComponentName[] {getComponentName()});
        startActivity(open);
    }

    private void desktop() {
        WebSettings settings = tab().web.getSettings();
        String agent = WebSettings.getDefaultUserAgent(this);
        boolean mobile = settings.getUserAgentString().equals(agent);
        settings.setUserAgentString(mobile ? agent.replaceFirst("\\([^)]*\\)", "(X11; Linux x86_64)").replace(" Mobile", "") : null);
        tab().web.reload();
        toast(mobile ? "Showing the desktop site" : "Showing the mobile site");
    }

    private void pdf() {
        Tab tab = tab();
        String name = Streams.fileName(tab.title(), "");
        ((PrintManager) getSystemService(PRINT_SERVICE)).print(name, tab.web.createPrintDocumentAdapter(name), new PrintAttributes.Builder().build());
        toast("Choose “Save as PDF” as the printer");
    }

    private void reader() {
        Tab from = tab();
        if (from.home() || from.reader) { toast("Reading mode works on web pages."); return; }
        String address = from.page;
        from.web.evaluateJavascript("(() => { " + store.asset("Readability.js") + "\nreturn JSON.stringify(new Readability(document.cloneNode(true)).parse()); })()", result -> {
            try {
                JSONObject article = new JSONObject((String) new JSONTokener(result).nextValue());
                if (article.optString("content").isEmpty()) throw new JSONException("empty");
                String title = Transfer.escape(article.isNull("title") ? "" : article.optString("title")), by = Transfer.escape(article.isNull("byline") ? "" : article.optString("byline"));
                Tab tab = open("", from.hidden);
                tab.reader = true;
                tab.page = address;
                // The article is shown without scripts, so nothing from the original page can run.
                tab.web.getSettings().setJavaScriptEnabled(false);
                tab.web.loadDataWithBaseURL(address, "<!doctype html><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><meta http-equiv=\"Content-Security-Policy\" "
                        + "content=\"default-src 'none'; img-src http: https: data:; style-src 'unsafe-inline'\"><title>" + title + " · Reader</title>"
                        + "<style>body{max-width:680px;margin:28px auto;padding:0 20px;font:19px/1.7 Georgia,serif;background:#fbfaf3;color:#203830;overflow-wrap:anywhere}"
                        + "h1{line-height:1.2}img{max-width:100%;height:auto}pre{overflow:auto}a{color:#246953}</style>"
                        + "<h1>" + title + "</h1><p><i>" + by + "</i></p>" + article.getString("content"), "text/html", "utf-8", address);
            } catch (JSONException | ClassCastException error) { toast("No article was found on this page."); }
        });
    }

    boolean pressed(Tab tab, WebView.HitTestResult hit) {
        int kind = hit.getType();
        String url = hit.getExtra();
        boolean link = kind == WebView.HitTestResult.SRC_ANCHOR_TYPE || kind == WebView.HitTestResult.SRC_IMAGE_ANCHOR_TYPE, image = kind == WebView.HitTestResult.IMAGE_TYPE;
        if (tab.home() || url == null || !url.startsWith("http") || !link && !image) return false;
        Sheet sheet = new Sheet(this, Filters.host(url));
        sheet.note(url.length() > 200 ? url.substring(0, 200) + "…" : url);
        sheet.row("plus", image ? "Open image in new tab" : "Open in new tab", null, false, () -> open(url, tab.hidden));
        if (!image) {
            if (!tab.hidden) sheet.row("private", "Open in private tab", null, false, () -> open(url, true));
            sheet.row("split", "Open in split view", null, false, () -> split(url));
        } else sheet.row("download", "Download image", null, false, () -> download(tab, url, tab.web.getSettings().getUserAgentString(), null, null));
        sheet.row("share", "Share", null, false, () -> startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, url), null)));
        sheet.show();
        return true;
    }

    void prompt(String title, String hint, String text, boolean secret, Given<String> then) {
        Sheet sheet = new Sheet(this, title);
        EditText field = sheet.field(hint, text, secret);
        sheet.button("OK", () -> { sheet.close(); then.got(field.getText().toString()); });
        sheet.show();
    }

    // Videos

    /** A page's video started or failed. Open it in our player when the user started it. */
    void videoEvent(Tab tab, String text) {
        if (!store.on("own_player", true) || tab.ownPage || !tabs.contains(tab) || played != null || Streams.ownPlayerOnly(Filters.host(tab.page))) return;
        try {
            JSONObject info = new JSONObject(text);
            double length = info.getDouble("length");
            boolean started = info.optBoolean("gesture") && (info.optBoolean("failed") || !info.optBoolean("muted")) && info.optBoolean("wide") && !(length > 0 && length < 15);
            if (started || info.optBoolean("alone")) openVideo(tab, info, true);
        } catch (JSONException ignored) { } // a page can imitate a frame's message
    }

    private void playVideo() {
        Tab tab = tab();
        String host = Filters.host(tab.page);
        if (Streams.ownPlayerOnly(host)) { toast(host + " allows its videos to play only in its own player."); return; }
        tab.web.evaluateJavascript("(() => { const v = [...document.querySelectorAll('video')].sort((a, b) => b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight)[0];"
                + "return v ? {time: v.currentTime || 0, sources: [v.currentSrc, ...[...v.querySelectorAll('source')].map(s => s.src)].filter(Boolean).map(u => ['', u])} : {time: 0, sources: []}; })()", found -> {
            try { openVideo(tab, new JSONObject(found), false); } catch (JSONException error) { toast("No video was found on this page. Start it first, then try again."); }
        });
    }

    private void openVideo(Tab tab, JSONObject info, boolean quiet) {
        List<String[]> sources = new ArrayList<>();
        for (JSONArray row : Store.rows(info.optJSONArray("sources") == null ? new JSONArray() : info.optJSONArray("sources")))
            if (row.optString(1).matches("https?://.*") && sources.size() < 20) sources.add(new String[] {row.optString(0), row.optString(1)});
        List<Media.Seen> seen = new ArrayList<>(pages.videos(tab));
        if (sources.isEmpty() && seen.isEmpty()) {
            if (!quiet) toast("No video was found on this page. Start it first, then try again.");
            return;
        }
        // A video inside a frame must be asked for on behalf of that frame's site.
        String page = tab.page, asker = info.optString("page", seen.isEmpty() ? "" : seen.get(seen.size() - 1).asker);
        String from = asker.matches("https?://.*") && !Filters.host(asker).equals(Filters.host(page)) ? asker : page;
        long at = (long) (info.optDouble("time", 0) * 1000);
        CookieManager cookies = pages.cookies(tab);
        String title = tab.title();
        played = tab;
        work(() -> Media.resolve(getApplicationContext(), title, from, cookies, seen, sources), (media, error) -> {
            if (error != null || !tabs.contains(tab) || !tab.page.equals(page)) {
                played = null;
                if (error != null && (!quiet || error instanceof Streams.Protected)) toast(String.valueOf(error.getMessage()));
                return;
            }
            tab.web.evaluateJavascript("document.querySelectorAll('video,audio').forEach(v => v.pause())", null);
            mute(tab, true); // also covers players inside frames
            Media.current = media;
            startActivity(new Intent(this, PlayerActivity.class).putExtra("at", at));
        });
    }

    private void mute(Tab tab, boolean on) { if (WebViewFeature.isFeatureSupported(WebViewFeature.MUTE_AUDIO)) WebViewCompat.setAudioMuted(tab.web, on || tab.muted); }

    // Files

    void openFile(String type, Given<Uri> then) {
        fileThen = then;
        startFile(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType(type));
    }

    void createFile(String name, String type, Given<Uri> then) {
        fileThen = then;
        startFile(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(type).putExtra(Intent.EXTRA_TITLE, name));
    }

    private void startFile(Intent intent) {
        intent.addCategory(Intent.CATEGORY_OPENABLE).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        try { startActivityForResult(intent, FILE); } catch (ActivityNotFoundException error) { toast("This phone has no file picker."); }
    }

    boolean chooseFile(ValueCallback<Uri[]> done, Intent intent) {
        if (pageFile != null) pageFile.onReceiveValue(null);
        pageFile = done;
        try { startActivityForResult(intent, PAGE_FILE); return true; } catch (ActivityNotFoundException error) { pageFile = null; return false; }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        if (request == PAGE_FILE && pageFile != null) {
            pageFile.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            pageFile = null;
        }
        if (request == FILE && fileThen != null) {
            Given<Uri> then = fileThen;
            fileThen = null;
            if (result == RESULT_OK && data != null && data.getData() != null) then.got(data.getData());
        }
    }

    void allow(List<String> needs, Given<Boolean> then) {
        boolean all = true;
        for (String need : needs) all &= checkSelfPermission(need) == PackageManager.PERMISSION_GRANTED;
        if (all) { then.got(true); return; }
        allowThen = then;
        requestPermissions(needs.toArray(new String[0]), ALLOW);
    }

    @Override public void onRequestPermissionsResult(int request, String[] names, int[] results) {
        if (request != ALLOW || allowThen == null) return;
        Given<Boolean> then = allowThen;
        allowThen = null;
        boolean some = false, all = results.length > 0;
        for (int i = 0; i < results.length; i++) { boolean ok = results[i] == PackageManager.PERMISSION_GRANTED; some |= ok; all &= ok; }
        then.got(names.length > 0 && names[0].contains("LOCATION") ? some : all); // an approximate location is enough
    }

    void download(Tab tab, String link, String agent, String disposition, String type) {
        if (tab.web.getUrl() != null) tab.page = tab.web.getUrl(); // the page itself stays where it is
        if (link.startsWith("blob:") || link.startsWith("data:")) {
            String name = URLUtil.guessFileName(link.startsWith("data:") ? "https://file/download" : link.replaceFirst("^blob:", ""), disposition, type);
            tab.web.evaluateJavascript("fetch(" + JSONObject.quote(link) + ").then(r => r.blob()).then(b => { const f = new FileReader(); f.onload = () => traceleafApp.postMessage(JSON.stringify([0, 'file', "
                    + JSONObject.quote(name) + ", f.result])); f.readAsDataURL(b); })", null);
            return;
        }
        if (!link.startsWith("http")) { toast("This kind of download is not supported"); return; }
        String name = URLUtil.guessFileName(link, disposition, type);
        new AlertDialog.Builder(this).setTitle("Download file?").setMessage(name + "\nfrom " + Filters.host(link)).setPositiveButton("Download", (dialog, which) -> {
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(link)).setMimeType(type).setTitle(name)
                    .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED).addRequestHeader("User-Agent", agent);
            String cookies = pages.cookies(tab).getCookie(link);
            if (cookies != null) request.addRequestHeader("Cookie", cookies);
            if (!tab.home()) request.addRequestHeader("Referer", tab.page.replaceFirst("#.*$", ""));
            if (Build.VERSION.SDK_INT >= 29) request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            else request.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(request);
            toast("Downloading " + name);
        }).setNegativeButton("Cancel", null).show();
    }

    /** A file that a page made, as a data address. */
    void madeFile(String wanted, String data) {
        int comma = data.indexOf(',');
        if (screenView != null || !data.startsWith("data:") || comma < 0) return;
        String type = data.substring(5, comma).replaceFirst(";.*$", ""), name = wanted.isEmpty() ? URLUtil.guessFileName("https://file/download", null, type) : wanted;
        new AlertDialog.Builder(this).setTitle("Download file?").setMessage(name + "\nmade by this page").setPositiveButton("Download", (dialog, which) -> work(() -> {
            byte[] bytes = android.util.Base64.decode(data.substring(comma + 1), android.util.Base64.DEFAULT);
            int dot = name.lastIndexOf('.');
            SaveService.publish(getApplicationContext(), new ByteArrayInputStream(bytes), Streams.fileName(dot > 0 ? name.substring(0, dot) : name, dot > 0 ? name.substring(dot).replaceAll("[^.\\w-]", "") : ""), type.isEmpty() ? "application/octet-stream" : type);
            return null;
        }, (done, error) -> toast(error == null ? "Saved " + name : "Could not save " + name))).setNegativeButton("Cancel", null).show();
    }

    private void downloads() {
        Sheet sheet = new Sheet(this, "Downloads");
        DownloadManager manager = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
        int shown = 0;
        try (Cursor files = manager.query(new DownloadManager.Query())) {
            while (files != null && files.moveToNext() && shown++ < 50) {
                long id = files.getLong(files.getColumnIndexOrThrow(DownloadManager.COLUMN_ID)), size = files.getLong(files.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)), got = files.getLong(files.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR));
                int status = files.getInt(files.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS));
                String type = files.getString(files.getColumnIndexOrThrow(DownloadManager.COLUMN_MEDIA_TYPE));
                boolean done = status == DownloadManager.STATUS_SUCCESSFUL;
                String state = done ? "Complete" : status == DownloadManager.STATUS_FAILED ? "Failed" : size > 0 ? got * 100 / size + "%" : "Waiting";
                LinearLayout row = sheet.row("download", files.getString(files.getColumnIndexOrThrow(DownloadManager.COLUMN_TITLE)), state, true, () -> {
                    Uri place = manager.getUriForDownloadedFile(id);
                    if (!done || place == null) return;
                    try { startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(place, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)); } catch (ActivityNotFoundException error) { toast("No app can open this file"); }
                });
                if (!done) sheet.side(row, "close", "Cancel download", () -> { manager.remove(id); sheet.body.removeView(row); });
            }
        }
        if (shown == 0) sheet.note("Files you download appear here.");
        sheet.quiet("Open the Downloads folder", () -> { sheet.close(); try { startActivity(new Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)); } catch (ActivityNotFoundException error) { toast("No file app was found"); } });
        sheet.show();
    }

    // Full screen

    private void bars(boolean on) {
        if (Build.VERSION.SDK_INT < 30) { root.setSystemUiVisibility(on ? 0 : View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY); return; }
        WindowInsetsController bars = getWindow().getInsetsController();
        bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        if (on) bars.show(WindowInsets.Type.systemBars()); else bars.hide(WindowInsets.Type.systemBars());
    }

    private void bare(boolean on) {
        bare = on;
        top.setVisibility(on ? View.GONE : View.VISIBLE);
        bottom.setVisibility(on ? View.GONE : View.VISIBLE);
        progress.setVisibility(on ? View.GONE : View.INVISIBLE);
        showMarks();
        bars(!on);
        if (on) toast("Press Back to leave full screen");
    }

    void fullscreen(View view, WebChromeClient.CustomViewCallback done) {
        if (screenView != null) leaveFullscreen();
        screenView = view;
        screenDone = done;
        view.setBackgroundColor(Color.BLACK);
        root.addView(view, new FrameLayout.LayoutParams(-1, -1));
        bars(false);
    }

    void leaveFullscreen() {
        if (screenView == null) return;
        root.removeView(screenView);
        screenView = null;
        screenDone.onCustomViewHidden();
        bars(!bare);
    }

    // Life cycle

    List<String[]> pagesOpen() {
        List<String[]> found = new ArrayList<>();
        for (Tab tab : tabs) if (!tab.hidden && !tab.home() && tab.page.startsWith("http")) found.add(new String[] {tab.page.replaceFirst("//[^/@]*@", "//"), tab.title()});
        return found;
    }

    JSONArray openPages() {
        JSONArray found = new JSONArray();
        for (String[] page : pagesOpen()) found.put(new JSONArray().put(page[0]).put(page[1]));
        return found;
    }

    private void restore() {
        JSONArray saved = store.list("session");
        for (int i = 0; i < saved.length(); i++) {
            JSONArray row = saved.optJSONArray(i);
            String url = row == null ? saved.optString(i) : row.optString(0); // the first version saved bare addresses
            if (!url.matches("https?://.*")) continue;
            Tab tab = add(false);
            tab.pending = tab.page = url;
            tab.saved = row == null ? "" : row.optString(1);
            if (row != null && !row.optString(2).isEmpty()) tab.group = row.optString(2);
        }
    }

    private void remember() {
        JSONArray session = new JSONArray();
        int at = 0;
        for (Tab tab : tabs) {
            if (tab.hidden || !tab.page.startsWith("http")) continue;
            if (tab == tab()) at = session.length();
            session.put(new JSONArray().put(tab.page).put(tab.title()).put(tab.group == null ? "" : tab.group));
        }
        store.put("session", session);
        store.prefs.edit().putInt("current", at).apply();
        CookieManager.getInstance().flush();
    }

    private void visit(Intent intent) {
        Uri url = intent == null || !Intent.ACTION_VIEW.equals(intent.getAction()) ? null : intent.getData();
        if (url == null || !("http".equals(url.getScheme()) || "https".equals(url.getScheme())) || HOME_HOST.equals(url.getHost())) return;
        intent.setAction(null); // not again after the window is rebuilt
        if (tab().home() && !tab().hidden) load(tab(), url.toString()); else open(url.toString(), false);
    }

    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); setIntent(intent); visit(intent); }

    @Override public void onConfigurationChanged(Configuration now) { super.onConfigurationChanged(now); layOut(); }

    @Override protected void onResume() {
        super.onResume();
        if (played == null || Media.current == null) return;
        // Back from the player: the user chose this page's own player, so keep to it until they leave the page.
        played.ownPage = true;
        if (tabs.contains(played)) mute(played, false);
        played = null;
    }

    @Override protected void onPause() {
        super.onPause();
        remember();
        panels.syncNow(true);
    }

    @Override protected void onDestroy() {
        super.onDestroy();
        for (Tab tab : tabs) tab.web.destroy();
        workers.shutdown();
    }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() {
        if (screenView != null) leaveFullscreen();
        else if (bare) bare(false);
        else if (findBar.getVisibility() == View.VISIBLE) closeFind();
        else if (ai.getVisibility() == View.VISIBLE) ai.setVisibility(View.GONE);
        else if (tab().web.canGoBack()) tab().web.goBack();
        else if (!tab().home() || tabs.size() > 1) close(current);
        else super.onBackPressed();
    }
}
