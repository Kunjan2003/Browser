package io.github.kunjan2003.traceleaf;

import android.graphics.Bitmap;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.view.PixelCopy;
import android.widget.EditText;
import android.widget.ImageView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import io.github.kunjan2003.traceleaf.core.Http;
import io.github.kunjan2003.traceleaf.core.Json;
import io.github.kunjan2003.traceleaf.core.Transfer;

/** The evidence trail: pictures of pages with notes, exported as the same report as on the desktop. */
final class Trail {
    private final MainActivity app;

    Trail(MainActivity app) { this.app = app; }

    private List<JSONArray> steps() { return Store.rows(app.store.list("trail")); } // {title, address, note, time, file}

    private File file(String name) { return new File(new File(app.getFilesDir(), "trail"), name); }

    void show() {
        Sheet sheet = new Sheet(app, "Evidence trail");
        List<JSONArray> steps = steps();
        sheet.note(steps.isEmpty() ? "Capture the pages you visit, add notes, and export them as one report." : steps.size() + " captured, in order.");
        for (int i = 0; i < steps.size(); i++) {
            JSONArray step = steps.get(i);
            android.widget.LinearLayout row = sheet.row("trail", (i + 1) + ". " + step.optString(0), step.optString(2), false, () -> look(step));
            int index = i;
            sheet.side(row, "close", "Remove step " + (i + 1), () -> { remove(index); sheet.close(); show(); });
        }
        sheet.button("Capture this page", () -> { sheet.close(); new Handler(Looper.getMainLooper()).postDelayed(this::capture, 400); });
        if (!steps.isEmpty()) sheet.quiet("Export trail", () -> {
            sheet.close();
            app.createFile("traceleaf-trail.zip", "application/zip", this::export);
        });
        sheet.show();
    }

    private void remove(int index) {
        JSONArray kept = new JSONArray();
        List<JSONArray> steps = steps();
        for (int i = 0; i < steps.size(); i++) if (i != index) kept.put(steps.get(i));
        file(steps.get(index).optString(4)).delete();
        app.store.put("trail", kept);
    }

    private void look(JSONArray step) {
        Sheet sheet = new Sheet(app, step.optString(0));
        sheet.note(step.optString(1) + "\n" + step.optString(3));
        ImageView picture = new ImageView(app);
        picture.setAdjustViewBounds(true);
        picture.setImageURI(Uri.fromFile(file(step.optString(4))));
        sheet.body.addView(picture);
        sheet.note(step.optString(2));
        sheet.show();
    }

    private void capture() {
        Tab tab = app.tab();
        if (tab.web.getWidth() == 0) return;
        int[] at = new int[2];
        tab.web.getLocationInWindow(at);
        Bitmap picture = Bitmap.createBitmap(tab.web.getWidth(), tab.web.getHeight(), Bitmap.Config.ARGB_8888);
        String title = tab.title(), url = tab.home() ? "traceleaf:home" : tab.page.replaceFirst("//[^/@]*@", "//");
        PixelCopy.request(app.getWindow(), new Rect(at[0], at[1], at[0] + picture.getWidth(), at[1] + picture.getHeight()), picture, result -> {
            if (result != PixelCopy.SUCCESS) { app.toast("The page image could not be captured."); return; }
            Sheet sheet = new Sheet(app, "Describe this step");
            EditText note = sheet.field("What did you expect? What did you observe?", "", false);
            sheet.button("Save step", () -> {
                String name = System.currentTimeMillis() + ".png";
                file(name).getParentFile().mkdirs();
                try (FileOutputStream out = new FileOutputStream(file(name))) {
                    picture.compress(Bitmap.CompressFormat.PNG, 100, out);
                } catch (IOException error) { app.toast(String.valueOf(error.getMessage())); return; }
                app.store.put("trail", app.store.list("trail").put(new JSONArray().put(title).put(url).put(note.getText().toString().trim()).put(Json.now()).put(name)));
                sheet.close();
                app.toast("Step captured");
            });
            sheet.show();
        }, new Handler(Looper.getMainLooper()));
    }

    private void export(Uri place) {
        List<JSONArray> steps = steps();
        app.work(() -> {
            StringBuilder cards = new StringBuilder();
            JSONArray records = new JSONArray();
            try (OutputStream raw = app.getContentResolver().openOutputStream(place, "wt"); ZipOutputStream out = new ZipOutputStream(raw)) {
                for (int i = 0; i < steps.size(); i++) {
                    JSONArray step = steps.get(i);
                    String name = String.format(java.util.Locale.ROOT, "images/step-%03d.png", i + 1);
                    out.putNextEntry(new ZipEntry(name));
                    try (FileInputStream in = new FileInputStream(file(step.getString(4)))) { out.write(Http.read(in, 40 << 20)); }
                    records.put(new JSONObject().put("title", step.getString(0)).put("url", step.getString(1)).put("note", step.getString(2)).put("created", step.getString(3)).put("image", name));
                    cards.append("<article><small>STEP ").append(i + 1).append(" · ").append(Transfer.escape(step.getString(3))).append("</small><h2>").append(Transfer.escape(step.getString(0)))
                            .append("</h2><code>").append(Transfer.escape(step.getString(1))).append("</code><p>").append(Transfer.escape(step.getString(2))).append("</p><img src=\"").append(name).append("\" alt=\"Captured viewport\"></article>");
                }
                out.putNextEntry(new ZipEntry("trail.json"));
                out.write(records.toString(2).getBytes("UTF-8"));
                out.putNextEntry(new ZipEntry("index.html"));
                out.write(("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                        + "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src 'self'; style-src 'unsafe-inline'\"><title>Traceleaf trail</title>"
                        + "<style>body{background:#f3f5ec;color:#203830;max-width:940px;margin:48px auto;padding:0 20px;font:16px system-ui}article{background:white;border:1px solid #cbd6c5;border-radius:12px;padding:24px;margin:20px 0}"
                        + "img{width:100%;height:auto}small{color:#456355}p{white-space:pre-wrap}h2,p,code{overflow-wrap:anywhere}</style><h1>Traceleaf trail</h1>" + cards).getBytes("UTF-8"));
            }
            return steps.size();
        }, (count, error) -> app.toast(error == null ? "Exported " + count + " steps" : "Could not export: " + error.getMessage()));
    }
}
