package io.github.kunjan2003.traceleaf;

import android.text.InputType;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.util.ArrayList;
import java.util.List;

import io.github.kunjan2003.traceleaf.core.Ai;
import io.github.kunjan2003.traceleaf.core.Filters;
import io.github.kunjan2003.traceleaf.core.Json;

/** Summaries, questions and tasks done one approved step at a time, as in the desktop panel. */
final class AiPanel extends LinearLayout {
    private interface Page { void got(JSONObject page) throws JSONException; }

    private final MainActivity app;
    private final TextView notice, output, approve, stop;
    private final List<View> starts = new ArrayList<>();
    private final ScrollView scroll;
    private final EditText input;
    private JSONArray messages = new JSONArray(), log;
    private String about = "", task, key = "";
    private JSONObject step, config;
    private Tab on;
    private int run;

    AiPanel(MainActivity app) {
        super(app);
        this.app = app;
        setOrientation(VERTICAL);
        setBackgroundColor(Look.BAR);
        int gap = Look.dp(app, 10);
        setPadding(gap, gap / 2, gap, gap / 2);
        LinearLayout top = line();
        notice = Look.text(app, "", 13, Look.SOFT);
        top.addView(notice, new LayoutParams(0, -2, 1));
        top.addView(Look.button(app, "settings", "AI settings", v -> settings(this::refresh)));
        top.addView(Look.button(app, "close", "Close AI assistant", v -> { stop(); setVisibility(GONE); }));
        // Plain text, so an answer can never load images or run anything.
        output = Look.text(app, "", 15, Look.INK);
        output.setTextIsSelectable(true);
        scroll = new ScrollView(app);
        scroll.addView(output);
        addView(scroll, new LayoutParams(-1, 0, 1));
        input = new EditText(app);
        input.setHint("Ask about this page, or describe a task");
        input.setTextSize(15);
        input.setTextColor(Look.INK);
        input.setHintTextColor(Look.SOFT);
        input.setSingleLine();
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setBackground(Look.round(Look.FIELD, gap));
        input.setPadding(gap, gap, gap, gap);
        input.setOnEditorActionListener((view, action, event) -> { question(); return true; });
        addView(input, new LayoutParams(-1, -2));
        LinearLayout first = line(), second = line();
        starts.add(button(first, "Summarise", () -> ask("Summarise this page: one sentence with the main point, then up to five short points.")));
        starts.add(button(first, "Ask", this::question));
        starts.add(button(first, "Do it for me", this::act));
        approve = button(second, "Approve step", this::approve);
        stop = button(second, "Stop", this::stop);
        busy(false, false);
        setVisibility(GONE);
    }

    private LinearLayout line() {
        LinearLayout line = new LinearLayout(app);
        line.setGravity(android.view.Gravity.CENTER_VERTICAL);
        addView(line, new LayoutParams(-1, -2));
        return line;
    }

    private TextView button(LinearLayout line, String text, Runnable action) {
        TextView button = Look.text(app, text, 14, 0xFFFFFFFF);
        int gap = Look.dp(app, 4);
        button.setGravity(android.view.Gravity.CENTER);
        button.setBackground(Look.round(Look.GREEN, 2.5f * gap));
        button.setPadding(gap, 3 * gap, gap, 3 * gap);
        button.setOnClickListener(view -> action.run());
        LayoutParams place = new LayoutParams(0, -2, 1);
        place.setMargins(gap / 2, gap, gap / 2, 0);
        line.addView(button, place);
        return button;
    }

    void refresh() {
        JSONObject saved = app.store.object("ai");
        notice.setText(saved.has("url") ? "Pressing a button sends this page's text to " + Filters.host(saved.optString("url")) + "." : "Choose an AI service in settings first.");
    }

    private void enable(View view, boolean on) { view.setEnabled(on); view.setAlpha(on ? 1 : 0.4f); }

    private void busy(boolean working, boolean waiting) {
        for (View view : starts) enable(view, !working);
        enable(approve, waiting);
        enable(stop, working);
    }

    private void say(String text) {
        output.append(text + "\n\n");
        scroll.post(() -> scroll.fullScroll(FOCUS_DOWN));
        input.clearFocus();
    }

    private void settings(Runnable then) {
        Sheet sheet = new Sheet(app, "AI service");
        sheet.note("Choose who answers. Online services need an API key and charge your account there. The key is kept in your password vault.");
        JSONObject old = app.store.object("ai");
        String[] kind = {old.optString("kind", Ai.PRESETS[0][1])};
        List<EditText> fields = new ArrayList<>();
        TextView chosen = sheet.quiet("Service: " + old.optString("preset", Ai.PRESETS[0][0]), () -> { });
        fields.add(sheet.field("Address", old.optString("url", Ai.PRESETS[0][2]), false));
        fields.add(sheet.field("Model", old.optString("model", Ai.PRESETS[0][3]), false));
        fields.add(sheet.field(old.optBoolean("has_key") ? "Leave empty to keep the saved key" : "API key", "", true));
        chosen.setOnClickListener(view -> {
            Sheet list = new Sheet(app, "Service");
            for (String[] preset : Ai.PRESETS) list.row(null, preset[0], null, false, () -> {
                chosen.setText("Service: " + preset[0]);
                kind[0] = preset[1];
                fields.get(0).setText(preset[2]);
                fields.get(1).setText(preset[3]);
            });
            list.show();
        });
        TextView problem = sheet.note("");
        problem.setTextColor(Look.WARN);
        sheet.button("Save service", () -> {
            String url = fields.get(0).getText().toString().trim(), model = fields.get(1).getText().toString().trim(), secret = fields.get(2).getText().toString().trim();
            if (!Ai.safe(url) || model.isEmpty()) { problem.setText("Enter an https:// address and a model name."); return; }
            // A key belongs to one address, so changing the address drops the old key.
            boolean moved = old.has("url") && !old.optString("url").equals(url), change = !secret.isEmpty() || moved && old.optBoolean("has_key");
            Runnable save = () -> {
                try {
                    if (change) { app.store.vault.secret("ai", secret); app.store.saveVault(); }
                    app.store.put("ai", new JSONObject().put("preset", chosen.getText().toString().replaceFirst("^Service: ", "")).put("kind", kind[0]).put("url", url).put("model", model)
                            .put("has_key", !secret.isEmpty() || old.optBoolean("has_key") && !moved));
                } catch (Exception error) { problem.setText(String.valueOf(error.getMessage())); return; }
                sheet.close();
                then.run();
            };
            if (change) app.panels.unlock(save); else save.run();
        });
        sheet.show();
    }

    /** Runs then with the service and key in place, asking for whatever is missing. */
    private void ready(Runnable then) {
        config = app.store.object("ai");
        if (!config.has("url")) { settings(() -> { refresh(); ready(then); }); return; }
        if (!config.optBoolean("has_key")) { key = ""; then.run(); return; }
        app.panels.unlock(() -> { key = app.store.vault.secret("ai"); then.run(); });
    }

    private void snapshot(Page then) {
        int mine = ++run;
        app.tab().web.evaluateJavascript(app.store.asset("snapshot.js"), result -> {
            if (mine != run) return;
            try {
                Object text = new JSONTokener(result).nextValue();
                if (text instanceof String) { then.got(new JSONObject((String) text)); return; }
            } catch (JSONException ignored) { }
            busy(false, false);
            say("This page could not be read.");
        });
    }

    private interface Reply { void got(String text) throws Exception; }

    private void request(String rules, JSONArray talk, Reply then) {
        int mine = run;
        JSONObject service = config;
        String secret = key;
        app.work(() -> Ai.chat(service, secret, rules, talk), (answer, error) -> {
            if (mine != run) return; // stopped, or replaced by a newer request
            Exception problem = error;
            if (problem == null) try { then.got(answer); return; } catch (Exception failed) { problem = failed; }
            say("Problem: " + problem.getMessage());
            stop();
        });
    }

    private void question() {
        String text = input.getText().toString().trim();
        if (text.isEmpty() || !starts.get(1).isEnabled()) return;
        input.setText("");
        ask(text);
    }

    private void ask(String text) {
        ready(() -> {
            busy(true, false);
            say("You: " + text);
            snapshot(page -> {
                JSONArray talk = new JSONArray(messages.toString());
                if (!about.equals(page.optString("url")) || talk.length() == 0) {
                    about = page.optString("url");
                    talk = new JSONArray().put(Ai.pageMessage(page, text, 60000));
                } else talk.put(Ai.message("user", text));
                JSONArray asked = talk;
                request(Ai.READ_RULES, asked, reply -> {
                    messages = asked.put(Ai.message("assistant", reply));
                    say(reply);
                    busy(false, false);
                });
            });
        });
    }

    private void act() {
        String text = input.getText().toString().trim();
        if (text.isEmpty()) { say("Describe the task first, for example: search this site for blue shoes."); return; }
        ready(() -> {
            input.setText("");
            say("Task: " + text);
            task = text;
            log = new JSONArray();
            messages = new JSONArray();
            on = app.tab();
            next();
        });
    }

    private void next() {
        busy(true, false);
        if (log.length() >= 20 || app.tab() != on) {
            say(log.length() >= 20 ? "Stopped after 20 steps." : "Stopped because you changed tabs.");
            stop();
            return;
        }
        snapshot(page -> {
            StringBuilder elements = new StringBuilder();
            JSONArray list = page.getJSONArray("elements");
            for (int i = 0; i < list.length(); i++) elements.append(i).append(": ").append(list.getJSONObject(i).optString("kind")).append(' ').append(list.getJSONObject(i).optString("label")).append('\n');
            JSONObject message = Ai.pageMessage(page, "<elements>\n" + elements + "</elements>\nSteps so far: " + Json.python(log) + "\nTask from the user: " + task, 12000);
            request(Ai.ACT_RULES, new JSONArray().put(message), reply -> {
                step = Ai.step(reply, page);
                if (step.getString("action").equals("done")) { say(step.optString("answer")); stop(); return; }
                about = page.optString("url");
                say("Next step: " + Ai.describe(step, page));
                busy(true, true);
            });
        });
    }

    private void approve() {
        int mine = run;
        busy(true, false);
        if (app.tab() != on || !about.equals(on.web.getUrl())) {
            say("The page changed, so I am looking again.");
            next();
            return;
        }
        if (step.optString("action").equals("open")) { on.web.loadUrl(step.optString("url")); acted(mine, "ok"); return; }
        String script = app.store.asset("act.js");
        int at = script.indexOf("%s");
        on.web.evaluateJavascript(script.substring(0, at) + step + script.substring(at + 2), result -> acted(mine, result));
    }

    private void acted(int mine, String result) {
        if (mine != run) return;
        try { log.put(new JSONObject(step.toString()).put("result", result)); } catch (JSONException ignored) { }
        postDelayed(() -> settle(mine, 0), 1200);
    }

    private void settle(int mine, int tries) {
        if (mine != run || task == null) return;
        if (on.web.getProgress() < 100 && tries < 30) postDelayed(() -> settle(mine, tries + 1), 500); else next();
    }

    private void stop() {
        run++;
        task = null;
        busy(false, false);
    }
}
