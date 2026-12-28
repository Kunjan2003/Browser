package io.github.kunjan2003.traceleaf;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.view.View;
import android.widget.ImageButton;
import android.widget.TextView;

import androidx.core.graphics.PathParser;

import org.json.JSONException;
import org.json.JSONObject;

/** Colours, icons and small parts that match the desktop app. */
final class Look {
    static final int INK = 0xFF1D2A24, SOFT = 0xFF5B6962, STRIP = 0xFFDDE5E0, BAR = 0xFFF7F9F7, FIELD = 0xFFE9EEEB, GREEN = 0xFF1F6B4F, PRIVATE = 0xFF3D2A5C, LINE = 0xFFDBE2DD, WARN = 0xFFB5561C;

    private Look() { }

    static int dp(Context context, float value) { return Math.round(value * context.getResources().getDisplayMetrics().density); }

    static Drawable icon(Context context, String name, int colour) {
        Path shape;
        try {
            shape = PathParser.createPathFromPathData(new JSONObject(Store.get(context).asset("icons.json")).getString(name));
        } catch (JSONException error) {
            throw new IllegalStateException(error);
        }
        int size = dp(context, 24);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(colour);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
        paint.setStrokeWidth((name.equals("menu") ? 3f : 1.9f) * size / 24);
        Matrix scale = new Matrix();
        scale.setScale(size / 24f, size / 24f);
        shape.transform(scale);
        return new Drawable() {
            @Override public void draw(Canvas canvas) {
                canvas.save();
                canvas.translate(getBounds().left + (getBounds().width() - size) / 2f, getBounds().top + (getBounds().height() - size) / 2f);
                canvas.drawPath(shape, paint);
                canvas.restore();
            }
            @Override public void setAlpha(int alpha) { paint.setAlpha(alpha); }
            @Override public void setColorFilter(ColorFilter filter) { paint.setColorFilter(filter); }
            @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
            @Override public int getIntrinsicWidth() { return size; }
            @Override public int getIntrinsicHeight() { return size; }
        };
    }

    static GradientDrawable round(int colour, float radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(colour);
        shape.setCornerRadius(radius);
        return shape;
    }

    static ImageButton button(Context context, String icon, String label, View.OnClickListener action) {
        ImageButton button = new ImageButton(context);
        button.setImageDrawable(icon(context, icon, INK));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x22000000), null, round(-1, dp(context, 22))));
        button.setContentDescription(label);
        button.setMinimumWidth(dp(context, 44));
        button.setMinimumHeight(dp(context, 48));
        button.setPadding(dp(context, 8), 0, dp(context, 8), 0);
        button.setOnClickListener(action);
        return button;
    }

    static TextView text(Context context, String text, float size, int colour) {
        TextView view = new TextView(context);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(colour);
        return view;
    }
}
