package io.github.kunjan2003.traceleaf;

import android.app.DownloadManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.MediaStore;
import android.widget.Toast;

import androidx.annotation.OptIn;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.util.Clock;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.transformer.Composition;
import androidx.media3.transformer.DefaultDecoderFactory;
import androidx.media3.transformer.ExoPlayerAssetLoader;
import androidx.media3.transformer.ExportException;
import androidx.media3.transformer.ExportResult;
import androidx.media3.transformer.ProgressHolder;
import androidx.media3.transformer.Transformer;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayDeque;
import java.util.Map;

import io.github.kunjan2003.traceleaf.core.Streams;

/** Saves streamed videos while the app is in the background. Pieces are joined into one MP4 without re-encoding. */
@OptIn(markerClass = UnstableApi.class)
public class SaveService extends Service {
    private static final class Job { Media media; Streams.Quality quality; String name; }

    private static final ArrayDeque<Job> waiting = new ArrayDeque<>();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Transformer transformer;

    static void save(Context context, Media media, Streams.Quality quality) {
        String label = quality.height > 0 ? " " + quality.label : "", ending = ".mp4";
        if (quality.playlist == null && media.video.kind.equals("file")) {
            // One plain file: the phone's own download manager resumes it and shows progress.
            String path = Uri.parse(quality.address).getPath();
            if (path != null && Streams.looksLikeFile(quality.address)) ending = path.substring(path.lastIndexOf('.')).toLowerCase(java.util.Locale.ROOT);
            String name = Streams.fileName(media.title + label, ending);
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(quality.address)).setTitle(name)
                    .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            for (Map.Entry<String, String> header : media.headers(quality.address).entrySet()) request.addRequestHeader(header.getKey(), header.getValue());
            if (Build.VERSION.SDK_INT >= 29) request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            else request.setDestinationInExternalFilesDir(context, Environment.DIRECTORY_DOWNLOADS, name);
            ((DownloadManager) context.getSystemService(DOWNLOAD_SERVICE)).enqueue(request);
            Toast.makeText(context, "Downloading " + name, Toast.LENGTH_LONG).show();
            return;
        }
        Job job = new Job();
        job.media = media;
        job.quality = quality;
        job.name = Streams.fileName(media.title + label, ".mp4");
        waiting.add(job);
        context.startForegroundService(new Intent(context, SaveService.class));
        Toast.makeText(context, "Downloading " + job.name, Toast.LENGTH_LONG).show();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    private Notification note(String title, int progress, boolean going) {
        Notification.Builder note = new Notification.Builder(this, "downloads").setContentTitle(title).setSmallIcon(android.R.drawable.stat_sys_download).setOngoing(going).setOnlyAlertOnce(true);
        if (going) note.setProgress(100, progress, progress <= 0);
        return note.build();
    }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("downloads", "Video downloads", NotificationManager.IMPORTANCE_LOW));
        Notification note = note("Downloading video", 0, true);
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC); else startForeground(1, note);
        if (transformer == null) next();
        return START_NOT_STICKY;
    }

    private void next() {
        Job job = waiting.poll();
        if (job == null) { stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); return; }
        File part = new File(getCacheDir(), "saving-" + System.nanoTime() + ".mp4");
        try {
            MediaItem item = new MediaItem.Builder().setUri(job.media.place(this, job.quality))
                    .setMimeType(job.media.video.kind.equals("dash") ? MimeTypes.APPLICATION_MPD : MimeTypes.APPLICATION_M3U8).build();
            transformer = new Transformer.Builder(this)
                    .setAssetLoaderFactory(new ExoPlayerAssetLoader.Factory(this, new DefaultDecoderFactory.Builder(this).build(), Clock.DEFAULT, new DefaultMediaSourceFactory(job.media.sources(this))))
                    .addListener(new Transformer.Listener() {
                        @Override public void onCompleted(Composition composition, ExportResult result) {
                            new Thread(() -> {
                                String problem = null;
                                try { publish(part, job.name); } catch (IOException error) { problem = error.getMessage(); }
                                String told = problem == null ? "Saved " + job.name : "Could not save " + job.name + ": " + problem;
                                handler.post(() -> done(told, part));
                            }).start();
                        }

                        @Override public void onError(Composition composition, ExportResult result, ExportException error) {
                            android.util.Log.e("Traceleaf", "download failed", error);
                            done("Could not save " + job.name + " (" + error.getErrorCodeName() + ")", part);
                        }
                    }).build();
            transformer.start(item, part.getPath());
            watch(job);
        } catch (IOException error) {
            done("Could not save " + job.name, part);
        }
    }

    private void watch(Job job) {
        Transformer mine = transformer;
        ProgressHolder holder = new ProgressHolder();
        handler.postDelayed(new Runnable() {
            @Override public void run() {
                if (transformer != mine) return;
                int state = mine.getProgress(holder);
                getSystemService(NotificationManager.class).notify(1, note(job.name, state == Transformer.PROGRESS_STATE_AVAILABLE ? holder.progress : 0, true));
                handler.postDelayed(this, 1000);
            }
        }, 1000);
    }

    private void done(String told, File part) {
        part.delete();
        transformer = null;
        android.util.Log.i("Traceleaf", told);
        Toast.makeText(this, told, Toast.LENGTH_LONG).show();
        getSystemService(NotificationManager.class).notify((int) (System.nanoTime() % 100000) + 2, note(told, 0, false));
        next();
    }

    private void publish(File part, String name) throws IOException {
        try (InputStream in = new FileInputStream(part)) { publish(this, in, name, "video/mp4"); }
    }

    /** Put a finished file into the phone's Downloads. */
    static void publish(Context context, InputStream from, String name, String type) throws IOException {
        OutputStream out;
        Uri place = null;
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            values.put(MediaStore.MediaColumns.MIME_TYPE, type);
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
            place = context.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (place == null) throw new IOException("Downloads is not available.");
            out = context.getContentResolver().openOutputStream(place);
        } else out = new java.io.FileOutputStream(new File(context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), name));
        try (OutputStream to = out) {
            byte[] piece = new byte[1 << 16];
            for (int size; (size = from.read(piece)) > 0; ) to.write(piece, 0, size);
        } catch (IOException error) {
            if (place != null) context.getContentResolver().delete(place, null, null);
            throw error;
        }
    }

    @Override public void onDestroy() {
        super.onDestroy();
        if (transformer != null) transformer.cancel();
    }
}
