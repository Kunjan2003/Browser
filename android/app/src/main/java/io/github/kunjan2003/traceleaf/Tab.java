package io.github.kunjan2003.traceleaf;

import android.graphics.Bitmap;
import android.webkit.WebView;

import org.json.JSONObject;

/** One open page. */
final class Tab {
    final WebView web;
    final boolean hidden;          // a private tab
    volatile String page = "";     // the main page's address, for the threads that load its parts
    String group, query = "", asked = "";
    String pending, saved = "";    // not loaded yet: a tab from the last session
    boolean saving;                // the user agreed to save a file that this page made
    boolean ownPage, reader, muted;
    Bitmap icon;
    int blocked;
    JSONObject shown;              // what the AI was last shown

    Tab(WebView web, boolean hidden) {
        this.web = web;
        this.hidden = hidden;
    }

    boolean home() { return page.isEmpty() || page.startsWith(MainActivity.HOME); }

    String title() {
        String title = web.getTitle();
        return home() ? hidden ? "Private tab" : "Home" : pending != null && !saved.isEmpty() ? saved : title == null || title.isEmpty() ? page : title;
    }
}
