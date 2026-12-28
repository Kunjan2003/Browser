package io.github.kunjan2003.traceleaf;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** The panel that slides up from the bottom. Every list, form and menu uses it. */
final class Sheet {
    interface Switch { void set(boolean on); }

    final Activity app;
    final Dialog dialog;
    final LinearLayout body;

    Sheet(Activity app, String title) {
        this.app = app;
        dialog = new Dialog(app);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        body = new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(16), dp(12), dp(16), dp(20));
        ScrollView scroll = new ScrollView(app);
        scroll.addView(body);
        scroll.setBackground(Look.round(Color.WHITE, dp(20)));
        dialog.setContentView(scroll);
        if (title != null) {
            TextView head = Look.text(app, title, 19, Look.INK);
            head.setTypeface(Typeface.DEFAULT_BOLD);
            head.setPadding(dp(4), dp(6), 0, dp(8));
            body.addView(head);
        }
    }

    int dp(float value) { return Look.dp(app, value); }

    Sheet show() {
        if (app.isFinishing()) return this;
        dialog.show();
        Window window = dialog.getWindow();
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        window.setGravity(Gravity.BOTTOM);
        window.setLayout(Math.min(app.getResources().getDisplayMetrics().widthPixels, dp(560)), ViewGroup.LayoutParams.WRAP_CONTENT);
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        return this;
    }

    void close() { if (dialog.isShowing()) dialog.dismiss(); }

    TextView note(String text) {
        TextView view = Look.text(app, text, 14, Look.SOFT);
        view.setPadding(dp(4), dp(4), dp(4), dp(8));
        body.addView(view);
        return view;
    }

    void heading(String text) {
        TextView view = Look.text(app, text, 13, Look.GREEN);
        view.setTypeface(Typeface.DEFAULT_BOLD);
        view.setPadding(dp(4), dp(14), 0, dp(4));
        body.addView(view);
    }

    /** One line that does something when tapped; it closes the panel first unless stay is set. */
    LinearLayout row(String icon, String title, String about, boolean stay, Runnable action) {
        LinearLayout row = new LinearLayout(app);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(dp(52));
        row.setPadding(dp(4), dp(6), dp(4), dp(6));
        if (icon != null) {
            android.widget.ImageView picture = new android.widget.ImageView(app);
            picture.setImageDrawable(Look.icon(app, icon, Look.GREEN));
            row.addView(picture, new LinearLayout.LayoutParams(dp(40), dp(28)));
        }
        LinearLayout words = new LinearLayout(app);
        words.setOrientation(LinearLayout.VERTICAL);
        TextView first = Look.text(app, title, 16, Look.INK);
        first.setMaxLines(2);
        first.setEllipsize(android.text.TextUtils.TruncateAt.END);
        words.addView(first);
        if (about != null && !about.isEmpty()) {
            TextView second = Look.text(app, about, 13, Look.SOFT);
            second.setMaxLines(2);
            second.setEllipsize(android.text.TextUtils.TruncateAt.END);
            words.addView(second);
        }
        row.addView(words, new LinearLayout.LayoutParams(0, -2, 1));
        if (action != null) {
            row.setBackgroundResource(android.R.drawable.list_selector_background);
            row.setOnClickListener(view -> { if (!stay) close(); action.run(); });
        }
        body.addView(row);
        return row;
    }

    void side(LinearLayout row, String icon, String label, Runnable action) {
        row.addView(Look.button(app, icon, label, view -> action.run()));
    }

    CheckBox check(String text, boolean on, Switch changed) {
        CheckBox box = new CheckBox(app);
        box.setText(text);
        box.setTextSize(16);
        box.setTextColor(Look.INK);
        box.setMinHeight(dp(48));
        box.setChecked(on);
        if (changed != null) box.setOnCheckedChangeListener((view, now) -> changed.set(now));
        body.addView(box);
        return box;
    }

    EditText field(String hint, String text, boolean secret) {
        EditText field = new EditText(app);
        field.setHint(hint);
        field.setTextColor(Look.INK);
        field.setHintTextColor(Look.SOFT);
        field.setSingleLine();
        field.setInputType(secret ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.setText(text);
        field.setBackground(Look.round(Look.FIELD, dp(12)));
        field.setPadding(dp(14), dp(12), dp(14), dp(12));
        LinearLayout.LayoutParams place = new LinearLayout.LayoutParams(-1, -2);
        place.setMargins(0, dp(6), 0, dp(6));
        body.addView(field, place);
        return field;
    }

    /** A filled button; the panel stays open so that the action can report a problem. */
    TextView button(String text, Runnable action) {
        TextView button = Look.text(app, text, 16, Color.WHITE);
        button.setGravity(Gravity.CENTER);
        button.setTypeface(Typeface.DEFAULT_BOLD);
        button.setBackground(Look.round(Look.GREEN, dp(12)));
        button.setPadding(dp(16), dp(13), dp(16), dp(13));
        button.setOnClickListener(view -> action.run());
        LinearLayout.LayoutParams place = new LinearLayout.LayoutParams(-1, -2);
        place.setMargins(0, dp(8), 0, 0);
        body.addView(button, place);
        return button;
    }

    TextView quiet(String text, Runnable action) {
        TextView button = button(text, action);
        button.setTextColor(Look.GREEN);
        button.setBackground(Look.round(Look.FIELD, dp(12)));
        return button;
    }
}
