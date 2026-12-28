package io.github.kunjan2003.traceleaf;

import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.PersistableBundle;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Iterator;
import java.util.List;

import io.github.kunjan2003.traceleaf.core.Address;
import io.github.kunjan2003.traceleaf.core.Box;
import io.github.kunjan2003.traceleaf.core.Filters;
import io.github.kunjan2003.traceleaf.core.Http;
import io.github.kunjan2003.traceleaf.core.Sync;
import io.github.kunjan2003.traceleaf.core.Transfer;
import io.github.kunjan2003.traceleaf.core.Vault;

/** Passwords, bookmarks in and out, sync, settings, ad lists and updates, as in extras.py and dialogs.py. */
final class Panels {
    private static final String[] LISTS = {"https://easylist.to/easylist/easylist.txt", "https://easylist.to/easylist/easyprivacy.txt", "https://easylist-downloads.adblockplus.org/indianlist.txt"};
    private static final int COST = 1 << 17;
    private final MainActivity app;
    private final Store store;
    private boolean asking, syncing;

    Panels(MainActivity app) { this.app = app; store = app.store; }

    // Passwords

    /** Runs then once the vault is open, asking for the master password when needed. */
    void unlock(Runnable then) {
        if (store.vault.open()) { then.run(); return; }
        boolean creating = !store.hasVault();
        Sheet sheet = new Sheet(app, creating ? "Create master password" : "Unlock passwords");
        sheet.note(creating ? "This password encrypts your saved logins and keys. It is not stored anywhere, so it cannot be recovered." : "Enter your master password.");
        EditText first = sheet.field("Master password", "", true), second = creating ? sheet.field("Repeat it", "", true) : null;
        TextView problem = sheet.note("");
        problem.setTextColor(Look.WARN);
        TextView[] button = new TextView[1];
        button[0] = sheet.button(creating ? "Create" : "Unlock", () -> {
            String password = first.getText().toString();
            if (creating && password.length() < 10) { problem.setText("Use at least 10 characters."); return; }
            if (creating && !password.equals(second.getText().toString())) { problem.setText("The two passwords are different."); return; }
            button[0].setEnabled(false);
            problem.setText("One moment…");
            JSONObject sealed = store.object("vault");
            app.work(() -> {
                Box box = creating ? new Box(password, null, COST) : Box.forSealed(password, sealed);
                return new Object[] {box, creating ? Vault.empty() : box.open(sealed)};
            }, (opened, error) -> {
                button[0].setEnabled(true);
                if (error != null) { problem.setText(error instanceof Box.WrongPassword ? "That password is not correct." : String.valueOf(error.getMessage())); return; }
                store.vault.box = (Box) opened[0];
                store.vault.items = (JSONObject) opened[1];
                if (creating && !save()) return;
                sheet.close();
                then.run();
            });
        });
        sheet.show();
    }

    private boolean save() {
        try { store.saveVault(); return true; } catch (Exception error) { app.toast("Could not save: " + error.getMessage()); return false; }
    }

    void loginEntered(Tab tab, String origin, String user, String password) {
        if (tab.hidden || asking || password.isEmpty() || store.list("never_save").toString().contains("\"" + origin.replace("/", "\\/") + "\"")) return;
        try {
            if (store.vault.open()) for (String[] row : store.vault.logins(origin)) if (row[1].equals(user) && row[2].equals(password)) return;
        } catch (JSONException ignored) { }
        asking = true;
        new AlertDialog.Builder(app).setTitle("Save password").setMessage("Save the password for " + (user.isEmpty() ? "this login" : user) + " on " + Filters.host(origin) + "?")
                .setPositiveButton("Save", (dialog, which) -> unlock(() -> {
                    try { store.vault.put(origin, user, password); } catch (JSONException error) { return; }
                    if (save()) app.toast("Password saved.");
                }))
                .setNeutralButton("Never for this site", (dialog, which) -> store.put("never_save", store.list("never_save").put(origin)))
                .setNegativeButton("Not now", null).setOnDismissListener(dialog -> asking = false).show();
    }

    void fill() {
        Tab tab = app.tab();
        String origin = Vault.origin(tab.page);
        if (tab.home() || origin.isEmpty()) { app.toast("Open the site first."); return; }
        unlock(() -> {
            List<String[]> found;
            try { found = store.vault.logins(origin); } catch (JSONException error) { return; }
            if (found.isEmpty()) { app.toast("No saved login for " + origin + "."); return; }
            if (found.size() == 1) { fill(tab, origin, found.get(0)); return; }
            Sheet sheet = new Sheet(app, "Fill login");
            for (String[] row : found) sheet.row("key", row[1].isEmpty() ? "(no user name)" : row[1], null, false, () -> fill(tab, origin, row));
            sheet.show();
        });
    }

    private void fill(Tab tab, String origin, String[] row) {
        // The page may have changed while a panel was open.
        if (!Vault.origin(String.valueOf(tab.web.getUrl())).equals(origin)) return;
        String script = store.asset("fill.js");
        int at = script.indexOf("%s");
        tab.web.evaluateJavascript(script.substring(0, at) + new JSONArray().put(row[1]).put(row[2]) + script.substring(at + 2),
                ok -> app.toast("true".equals(ok) ? "Login filled." : "There is no login form on this page."));
    }

    void passwords() {
        unlock(() -> {
            Sheet sheet = new Sheet(app, "Passwords");
            List<String[]> rows;
            try { rows = store.vault.logins(null); } catch (JSONException error) { return; }
            sheet.note(rows.isEmpty() ? "No saved logins yet. They are offered when you sign in to a site, or import them below." : (rows.size() == 1 ? "1 saved login" : rows.size() + " saved logins") + ", encrypted on this phone.");
            for (String[] row : rows) sheet.row("key", Filters.host(row[0]), row[1].isEmpty() ? "(no user name)" : row[1], true, () -> login(sheet, row));
            sheet.button("Import CSV", () -> app.openFile("*/*", place -> read(place, text -> {
                int added = store.vault.importCsv(text);
                if (save()) app.toast("Imported " + added + " logins. Delete the CSV file, since anyone can read it.");
                sheet.close();
                passwords();
            })));
            sheet.quiet("Lock", () -> { store.vault.lock(); store.syncBox = null; sheet.close(); app.toast("Locked"); });
            sheet.show();
        });
    }

    private void login(Sheet list, String[] row) {
        Sheet sheet = new Sheet(app, Filters.host(row[0]));
        sheet.note(row[0] + "\n" + row[1]);
        TextView shown = sheet.note("••••••••");
        sheet.button("Show password", () -> { shown.setText(row[2]); shown.setTextIsSelectable(true); });
        sheet.quiet("Copy password", () -> {
            ClipData clip = ClipData.newPlainText("password", row[2]);
            if (Build.VERSION.SDK_INT >= 33) {
                PersistableBundle secret = new PersistableBundle();
                secret.putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true);
                clip.getDescription().setExtras(secret);
            }
            ((ClipboardManager) app.getSystemService(Context.CLIPBOARD_SERVICE)).setPrimaryClip(clip);
            app.toast("Password copied");
        });
        sheet.quiet("Delete", () -> new AlertDialog.Builder(app).setMessage("Delete this login? It is also removed from your other devices at the next sync.")
                .setPositiveButton("Delete", (dialog, which) -> {
                    try { store.vault.delete(row[0], row[1]); } catch (JSONException error) { return; }
                    save();
                    sheet.close();
                    list.close();
                    passwords();
                }).setNegativeButton("Cancel", null).show());
        sheet.show();
    }

    // Files

    private interface Text { void got(String text) throws Exception; }

    private void read(Uri place, Text then) {
        app.work(() -> { try (InputStream in = app.getContentResolver().openInputStream(place)) { return new String(Http.read(in, 30 << 20), "UTF-8"); } }, (text, error) -> {
            Exception problem = error;
            if (problem == null) try { then.got(text); return; } catch (Exception failed) { problem = failed; }
            app.toast("Could not read the file: " + problem.getMessage());
        });
    }

    private void write(Uri place, String text) throws IOException {
        try (OutputStream out = app.getContentResolver().openOutputStream(place, "wt")) { out.write(text.getBytes("UTF-8")); }
    }

    void importBookmarks() {
        app.openFile("*/*", place -> read(place, text -> {
            List<String[]> found = Transfer.readBookmarks(text);
            store.mark(found);
            app.showMarks();
            app.toast("Imported " + found.size() + " bookmarks.");
        }));
    }

    void exportBookmarks() {
        List<String[]> rows = new ArrayList<>();
        for (JSONArray row : Store.rows(store.list("bookmarks"))) if (row.optString(0).startsWith("http")) rows.add(new String[] {row.optString(0), row.optString(1)});
        app.createFile("traceleaf-bookmarks.html", "text/html", place -> app.work(() -> { write(place, Transfer.writeBookmarks(rows)); return rows.size(); },
                (count, error) -> app.toast(error == null ? "Exported " + count + " bookmarks." : "Could not export: " + error.getMessage())));
    }

    // Sync

    private String device() { return store.text("device", Build.MODEL); }

    void sync() {
        unlock(() -> {
            Sheet sheet = new Sheet(app, "Sync");
            boolean on = store.prefs.contains("sync_file") && !store.vault.secret("sync").isEmpty();
            sheet.note("Bookmarks, logins, search engines and open tabs go into one encrypted file, traceleaf-sync.json, in a cloud folder you already use. The Windows app reads and writes the same file. History is not synced.");
            EditText name = sheet.field("Name of this phone", device(), false);
            EditText password = sheet.field(on ? "Sync password (leave empty to keep it)" : "Sync password, the same on every device", "", true);
            TextView problem = sheet.note("");
            problem.setTextColor(Look.WARN);
            if (on) sheet.button("Sync now", () -> { if (remember(name, password, problem, true)) { sheet.close(); syncNow(false); } });
            sheet.quiet("Use the sync file from another device", () -> {
                if (remember(name, password, problem, false)) { sheet.close(); app.openFile("*/*", this::useSyncFile); }
            });
            sheet.quiet("Create a new sync file", () -> {
                if (remember(name, password, problem, false)) { sheet.close(); app.createFile("traceleaf-sync.json", "application/json", this::useSyncFile); }
            });
            if (on) sheet.quiet("Turn off sync on this phone", () -> { store.prefs.edit().remove("sync_file").apply(); sheet.close(); app.toast("Sync is off"); });
            sheet.show();
        });
    }

    private boolean remember(EditText name, EditText password, TextView problem, boolean keep) {
        String secret = password.getText().toString();
        if (secret.isEmpty() && store.vault.secret("sync").isEmpty() || !secret.isEmpty() && secret.length() < 10) { problem.setText("Use a sync password of at least 10 characters."); return false; }
        if (!name.getText().toString().trim().isEmpty()) store.keep("device", name.getText().toString().trim());
        if (secret.isEmpty()) return true;
        store.syncBox = null;
        try { store.vault.secret("sync", secret); } catch (JSONException error) { return false; }
        return save();
    }

    private void useSyncFile(Uri place) {
        try {
            app.getContentResolver().takePersistableUriPermission(place, Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        } catch (SecurityException ignored) { } // still usable until the app is closed
        store.keep("sync_file", place.toString());
        syncNow(false);
    }

    void syncNow(boolean quiet) {
        if (syncing || !store.prefs.contains("sync_file") || !store.vault.open() || store.vault.secret("sync").isEmpty()) return;
        syncing = true;
        Uri place = Uri.parse(store.text("sync_file", ""));
        String device = device(), password = store.vault.secret("sync");
        JSONObject mine;
        try { mine = new JSONObject(store.collect(device, app.openPages()).toString()); } catch (JSONException error) { syncing = false; return; }
        Box known = store.syncBox;
        app.work(() -> {
            String text;
            try (InputStream in = app.getContentResolver().openInputStream(place)) { text = new String(Http.read(in, 30 << 20), "UTF-8"); }
            Box box = known;
            JSONObject other = new JSONObject();
            if (!text.trim().isEmpty()) {
                JSONObject sealed = new JSONObject(text);
                for (String part : new String[] {"v", "salt", "cost", "nonce", "data"}) if (!sealed.has(part)) throw new IOException("That is not a Traceleaf sync file.");
                if (box == null || !box.fits(sealed)) box = Box.forSealed(password, sealed);
                other = box.open(sealed);
            } else if (box == null) box = new Box(password, null, COST);
            JSONObject state = Sync.merge(other, mine);
            write(place, box.seal(state).toString());
            return new Object[] {box, state};
        }, (done, error) -> {
            syncing = false;
            Exception problem = error;
            if (problem == null) try {
                if (!store.vault.open()) return; // locked meanwhile; the file is already up to date
                store.syncBox = (Box) done[0];
                // Anything changed here while the file was being written still counts.
                store.apply(Sync.merge((JSONObject) done[1], store.collect(device, app.openPages())), device);
                app.showMarks();
                app.refresh();
                if (!quiet) app.toast("Sync complete.");
                return;
            } catch (Exception failed) { problem = failed; }
            app.toast("Sync did not finish: " + problem.getMessage());
        });
    }

    void otherTabs() {
        Sheet sheet = new Sheet(app, "Tabs on other devices");
        for (Iterator<String> names = store.otherDevices.keys(); names.hasNext(); ) {
            String name = names.next();
            JSONObject item = store.otherDevices.optJSONObject(name);
            sheet.heading(name);
            for (JSONArray row : Store.rows(item == null || item.optJSONArray("value") == null ? new JSONArray() : item.optJSONArray("value")))
                if (row.optString(0).matches("https?://.*")) sheet.row("tabs", row.optString(1).isEmpty() ? row.optString(0) : row.optString(1), Filters.host(row.optString(0)), false, () -> app.open(row.optString(0), false));
        }
        if (store.otherDevices.length() == 0) sheet.note("Nothing yet. Turn on sync on both devices first.");
        sheet.show();
    }

    // Settings

    void settings() {
        Sheet sheet = new Sheet(app, "Settings");
        sheet.row("search", "Default search engine", store.engine()[0], false, app::chooseEngine);
        sheet.check("Reopen my tabs when Traceleaf starts", store.on("restore", true), on -> store.on("restore", on));
        sheet.check("Play website videos in the Traceleaf player", store.on("own_player", true), on -> store.on("own_player", on));
        sheet.check("Block common ads and trackers", store.on("block", true), on -> store.on("block", on));
        sheet.check("Force dark mode on web pages (new tabs)", store.on("dark", false), on -> store.on("dark", on));
        sheet.check("Show the bookmarks bar", store.on("marks", true), on -> { store.on("marks", on); app.showMarks(); });
        sheet.check("Show news on the home page", store.on("news", true), on -> { store.on("news", on); app.home.fill(); });
        sheet.check("Check for new versions every day", store.on("updates", true), on -> store.on("updates", on));
        sheet.heading("Your own search engines");
        JSONArray custom = store.list("engines");
        for (int i = 0; i < custom.length(); i++) {
            JSONArray row = custom.optJSONArray(i);
            int index = i;
            LinearLayout line = sheet.row("search", row.optString(0) + "   @" + row.optString(1), row.optString(2), true, null);
            sheet.side(line, "close", "Remove " + row.optString(0), () -> {
                JSONArray kept = new JSONArray();
                for (int j = 0; j < custom.length(); j++) if (j != index) kept.put(custom.opt(j));
                engines(kept);
                sheet.close();
                settings();
            });
        }
        sheet.quiet("Add a search engine", () -> { sheet.close(); addEngine(); });
        sheet.note("Traceleaf " + app.version());
        sheet.show();
    }

    private void engines(JSONArray list) {
        store.put("engines", list);
        store.changed("setting", "engines", false, null);
        app.refresh();
    }

    void addEngine() {
        Sheet sheet = new Sheet(app, "Add a search engine");
        sheet.note("Use %s where the search words go.");
        EditText name = sheet.field("Name", "", false), key = sheet.field("Keyword", "", false), template = sheet.field("https://example.com/search?q=%s", "", false);
        TextView problem = sheet.note("");
        problem.setTextColor(Look.WARN);
        sheet.button("Add engine", () -> {
            String called = name.getText().toString().trim(), word = key.getText().toString().trim().replaceFirst("^@+", "").toLowerCase(java.util.Locale.ROOT), url = template.getText().toString().trim();
            boolean taken = false;
            for (String[] engine : store.engines()) taken |= engine[0].equals(called) || engine[1].equals(word);
            if (called.isEmpty() || word.isEmpty() || word.contains(" ")) problem.setText("Enter a name and a one-word keyword.");
            else if (taken) problem.setText("That name or keyword is already used.");
            else if (!Address.validTemplate(url)) problem.setText("The address must start with http:// or https:// and contain %s once, after the site name.");
            else {
                engines(store.list("engines").put(new JSONArray().put(called).put(word).put(url).put("Mine")));
                sheet.close();
                app.toast(called + " added");
            }
        });
        sheet.show();
    }

    void showAi() { app.showAi(); }

    // Ad lists

    void loadFilters() {
        app.work(() -> {
            StringBuilder starter = new StringBuilder();
            for (String name : store.asset("blocked.txt").trim().split("\\s+")) starter.append("||").append(name).append("^$third-party\n");
            Collection<String> texts = new ArrayList<>();
            texts.add(starter.toString());
            if (Pages.filters == null) Pages.filters = new Filters(texts); // works while the full lists are read
            File[] files = new File(app.getFilesDir(), "filters").listFiles((folder, name) -> name.endsWith(".txt"));
            if (files == null || files.length == 0) return null;
            for (File file : files) try (InputStream in = new java.io.FileInputStream(file)) { texts.add(new String(Http.read(in, 40 << 20), "UTF-8")); }
            Pages.filters = new Filters(texts);
            return null;
        }, (done, error) -> { if (error != null) app.toast("The ad-block lists could not be read."); });
    }

    void updateFilters(boolean quiet) {
        if (!quiet) app.toast("Updating ad-block lists…");
        app.work(() -> {
            File folder = new File(app.getFilesDir(), "filters");
            folder.mkdirs();
            int failed = 0;
            for (int i = 0; i < LISTS.length; i++)
                try {
                    byte[] data = Http.get(LISTS[i], null, 40 << 20);
                    String start = new String(data, 0, Math.min(200, data.length), "UTF-8").replaceFirst("^[\\s\uFEFF]+", "");
                    if (!start.startsWith("[Adblock") && !start.startsWith("!")) throw new IOException("not a filter list");
                    File part = new File(folder, i + ".part");
                    try (FileOutputStream out = new FileOutputStream(part)) { out.write(data); }
                    if (!part.renameTo(new File(folder, i + ".txt"))) throw new IOException("not saved");
                } catch (IOException error) { failed++; }
            return failed;
        }, (failed, error) -> {
            boolean good = error == null && failed == 0;
            if (good) store.prefs.edit().putLong("filters_at", System.currentTimeMillis()).apply();
            android.util.Log.i("Traceleaf", "ad lists " + (good ? "updated" : "failed"));
            if (!quiet) app.toast(good ? "Ad-block lists are up to date." : "Some ad-block lists could not be updated.");
            loadFilters();
        });
    }

    // Updates

    void checkUpdates(boolean quiet) {
        app.work(() -> {
            try {
                return new JSONObject(new String(Http.get("https://api.github.com/repos/Kunjan2003/Browser/releases/latest", null, 1 << 20), "UTF-8")).optString("tag_name");
            } catch (Http.Failed error) {
                if (error.code == 404) return ""; // nothing released yet
                throw error;
            }
        }, (tag, error) -> {
            if (error == null && newer(tag, app.version()))
                new AlertDialog.Builder(app).setTitle("Traceleaf " + tag.replaceFirst("^v", "") + " is available").setMessage("Open the download page?")
                        .setPositiveButton("Open", (dialog, which) -> app.open("https://github.com/Kunjan2003/Browser/releases", false)).setNegativeButton("Later", null).show();
            else if (!quiet) app.toast(error == null ? "You have the newest version." : "Could not check: " + error.getMessage());
        });
    }

    static boolean newer(String tag, String now) {
        if (!tag.matches("v?\\d{1,6}\\.\\d{1,6}\\.\\d{1,6}")) return false;
        String[] a = tag.replaceFirst("^v", "").split("\\."), b = now.split("\\.");
        for (int i = 0; i < 3; i++) if (!a[i].equals(b[i])) return Integer.parseInt(a[i]) > Integer.parseInt(b[i]);
        return false;
    }

    void daily() {
        long now = System.currentTimeMillis();
        if (store.on("block", true) && now - store.prefs.getLong("filters_at", 0) > 4 * 86400000L) updateFilters(true);
        if (store.on("updates", true) && now - store.prefs.getLong("update_at", 0) > 86400000L) {
            store.prefs.edit().putLong("update_at", now).apply();
            checkUpdates(true);
        }
    }
}
