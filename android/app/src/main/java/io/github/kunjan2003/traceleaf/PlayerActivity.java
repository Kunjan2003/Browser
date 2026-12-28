package io.github.kunjan2003.traceleaf;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PictureInPictureParams;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.util.Rational;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.annotation.OptIn;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.ui.PlayerView;

import java.io.IOException;

import io.github.kunjan2003.traceleaf.core.Streams;

/** The built-in video player: quality, speed, pop-out and download, as on the desktop. */
@OptIn(markerClass = UnstableApi.class)
public class PlayerActivity extends Activity {
    private static PlayerActivity shown;
    private Media media;
    private ExoPlayer player;
    private PlayerView view;
    private LinearLayout bar;
    private TextView message;
    private Button qualityButton, speedButton;
    private Streams.Quality quality;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        media = Media.current;
        if (media == null) { finish(); return; } // the app was restarted; the page is still there
        if (shown != null) shown.finish(); // one video at a time, also when the other is in the small window
        shown = this;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        view = new PlayerView(this);
        view.setContentDescription("Video");
        view.setShowNextButton(false);
        view.setShowPreviousButton(false);
        view.setControllerShowTimeoutMs(4000);
        root.addView(view, new FrameLayout.LayoutParams(-1, -1));
        bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBackgroundColor(0xB0101613);
        button("Back to page", v -> finish());
        TextView name = new TextView(this);
        name.setText(media.title + (media.video.live ? "  ·  live" : ""));
        name.setTextColor(Color.WHITE);
        name.setSingleLine();
        name.setEllipsize(android.text.TextUtils.TruncateAt.END);
        bar.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
        qualityButton = button("Quality", v -> chooseQuality());
        speedButton = button("1×", v -> chooseSpeed());
        speedButton.setContentDescription("Speed");
        if (getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)) button("Pop out", v -> popOut());
        button("Download", v -> chooseDownload());
        root.addView(bar, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));
        message = new TextView(this);
        message.setTextColor(Color.WHITE);
        message.setGravity(Gravity.CENTER);
        message.setPadding(40, 40, 40, 40);
        root.addView(message, new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER));
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets edge = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                bar.setPadding(edge.left, edge.top, edge.right, 0);
            }
            return insets;
        });
        setContentView(root);
        view.setControllerVisibilityListener((PlayerView.ControllerVisibilityListener) shown -> bar.setVisibility(isInPictureInPictureMode() ? View.GONE : shown));
        view.setFullscreenButtonClickListener(full -> setRequestedOrientation(full ? ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE : ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED));
        player = new ExoPlayer.Builder(this).setMediaSourceFactory(new DefaultMediaSourceFactory(media.sources(this))).setSeekBackIncrementMs(10000).setSeekForwardIncrementMs(10000).build();
        player.addListener(new Player.Listener() {
            @Override public void onPlayerError(PlaybackException error) {
                message.setText("This video could not be played here (" + error.getErrorCodeName() + ").\nPress “Back to page” to use the site's own player.");
                bar.setVisibility(View.VISIBLE);
            }
        });
        view.setPlayer(player);
        int limit = Store.get(this).prefs.getInt("height", 1080);
        Streams.Quality best = media.video.qualities.get(media.video.qualities.size() - 1);
        for (Streams.Quality one : media.video.qualities) if (one.height <= limit) { best = one; break; }
        play(best, getIntent().getLongExtra("at", 0));
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            getWindow().getInsetsController().setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            getWindow().getInsetsController().hide(WindowInsets.Type.systemBars());
        }
    }

    private Button button(String text, View.OnClickListener action) {
        Button button = new Button(this, null, android.R.attr.borderlessButtonStyle);
        button.setText(text);
        button.setAllCaps(false);
        button.setTextColor(Color.WHITE);
        button.setTextSize(13);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setPadding(24, 0, 24, 0);
        button.setOnClickListener(action);
        bar.addView(button);
        return button;
    }

    /** Start one quality, carrying on from the same moment. */
    private void play(Streams.Quality wanted, long at) {
        quality = wanted;
        qualityButton.setText(wanted.label);
        qualityButton.setContentDescription("Quality " + wanted.label);
        message.setText("");
        try {
            MediaItem.Builder item = new MediaItem.Builder().setUri(media.place(this, wanted));
            if (media.video.kind.equals("hls")) item.setMimeType(MimeTypes.APPLICATION_M3U8);
            if (media.video.kind.equals("dash")) item.setMimeType(MimeTypes.APPLICATION_MPD);
            player.setMediaItem(item.build(), at);
            player.prepare();
            player.play();
        } catch (IOException error) {
            message.setText(error.getMessage());
        }
    }

    /** Play and pause buttons on headphones and keyboards. */
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent event) { return view.dispatchMediaKeyEvent(event) || super.dispatchKeyEvent(event); }

    private String[] labels(String before) {
        String[] labels = new String[media.video.qualities.size()];
        for (int i = 0; i < labels.length; i++) labels[i] = before + media.video.qualities.get(i).label;
        return labels;
    }

    private void chooseQuality() {
        new AlertDialog.Builder(this).setTitle("Quality").setSingleChoiceItems(labels(""), media.video.qualities.indexOf(quality), (dialog, which) -> {
            dialog.dismiss();
            Streams.Quality chosen = media.video.qualities.get(which);
            // A fresh surface: some decoders do not stretch a smaller picture over the surface of a larger one.
            View surface = view.getVideoSurfaceView();
            surface.setVisibility(View.GONE);
            surface.post(() -> surface.setVisibility(View.VISIBLE));
            if (chosen.height > 0) Store.get(this).prefs.edit().putInt("height", chosen.height).apply();
            play(chosen, player.getPlaybackState() == Player.STATE_ENDED ? 0 : player.getCurrentPosition());
        }).show();
    }

    private void chooseSpeed() {
        float[] speeds = {0.5f, 0.75f, 1, 1.25f, 1.5f, 1.75f, 2};
        new AlertDialog.Builder(this).setTitle("Speed").setItems(new String[] {"0.5×", "0.75×", "1×", "1.25×", "1.5×", "1.75×", "2×"}, (dialog, which) -> {
            player.setPlaybackSpeed(speeds[which]);
            speedButton.setText((speeds[which] + "×").replace(".0×", "×"));
        }).show();
    }

    private void chooseDownload() {
        if (!media.video.canSave()) {
            new AlertDialog.Builder(this).setMessage(media.video.live ? "Live video cannot be downloaded." : "This video is encrypted, so it can only be watched.").setPositiveButton("OK", null).show();
            return;
        }
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 1);
        new AlertDialog.Builder(this).setTitle("Save only videos you have the right to keep")
                .setItems(labels("Download "), (dialog, which) -> SaveService.save(this, media, media.video.qualities.get(which))).show();
    }

    private void popOut() {
        view.hideController();
        enterPictureInPictureMode(new PictureInPictureParams.Builder().setAspectRatio(new Rational(16, 9)).build());
    }

    @Override public void onPictureInPictureModeChanged(boolean popped, Configuration configuration) {
        super.onPictureInPictureModeChanged(popped, configuration);
        bar.setVisibility(popped ? View.GONE : View.VISIBLE);
        view.setUseController(!popped);
    }

    @Override protected void onUserLeaveHint() {
        if (player != null && player.isPlaying() && getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)) popOut();
    }

    @Override protected void onStop() {
        super.onStop();
        if (player != null) player.pause();
        if (Build.VERSION.SDK_INT >= 26 && isInPictureInPictureMode()) finish(); // the small window was closed
    }

    @Override protected void onDestroy() {
        super.onDestroy();
        if (shown == this) shown = null;
        if (player != null) player.release();
    }
}
