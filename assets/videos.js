// Used by both apps. window.traceleafBridge gives the way to talk to the browser; see bridge code in each app.
(() => {
  // Only the main page can reach the browser, so a frame passes its news up to it.
  let send = info => top.postMessage({traceleafVideo: info}, "*");
  const alone = window === top && document.contentType.startsWith("video/");
  const broken = video => Boolean(video.error) || video.networkState === 3;
  const tell = video => {
    if (!(video instanceof HTMLVideoElement)) return;
    const name = s => s.getAttribute("label") || s.getAttribute("res") || s.getAttribute("size") || "";
    const listed = [...video.querySelectorAll("source")].map(s => [name(s), s.src]);
    send({failed: broken(video), alone, muted: video.muted || !video.volume, time: video.currentTime || 0, page: location.href,
      length: Number.isFinite(video.duration) ? video.duration : 0, wide: video.clientWidth >= 240 && video.clientHeight >= 130,
      gesture: navigator.userActivation.hasBeenActive, sources: listed.length ? listed : video.currentSrc ? [["", video.currentSrc]] : []});
  };
  const listen = () => {
    addEventListener("playing", e => tell(e.target), true);
    addEventListener("volumechange", e => e.target.paused === false && tell(e.target), true);
    addEventListener("error", e => tell(e.target.tagName === "SOURCE" ? e.target.parentElement : e.target), true);
    // A video this engine cannot decode fails before anyone presses play, so notice the press itself.
    addEventListener("play", e => e.target instanceof HTMLVideoElement && broken(e.target) && tell(e.target), true);
    addEventListener("click", e => { for (const video of document.querySelectorAll("video")) {
      const box = video.getBoundingClientRect();
      if (broken(video) && e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom) return tell(video);
    } }, true);
    for (const video of document.querySelectorAll("video")) if (broken(video) || !video.paused && video.readyState > 2) tell(video);
  };
  if (window !== top) return listen();
  traceleafBridge.then(channel => {
    send = info => channel.objects.logins.video(JSON.stringify(info));
    addEventListener("message", e => {
      const info = e.data?.traceleafVideo;
      if (info && e.source !== window) send({...info, alone: false, gesture: navigator.userActivation.hasBeenActive});
    });
    listen();
  });
})();
