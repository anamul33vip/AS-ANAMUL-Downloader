import os
import tempfile
from flask import Flask, request, jsonify, send_file, send_from_directory
from flask_cors import CORS
import yt_dlp

app = Flask(__name__, static_folder="www", static_url_path="")
CORS(app)

def build_strategies(mode, quality, outtmpl, download=True):
    strategies = []
    cookiefile = os.environ.get("YTDLP_COOKIES", "").strip()
    common = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": not download,
        "outtmpl": outtmpl,
        "nocheckcertificate": True,
    }
    if cookiefile and os.path.exists(cookiefile):
        common["cookiefile"] = cookiefile

    if mode == "picture":
        strategies.append(("thumbnail_primary", {**common, "skip_download": True, "writethumbnail": True}))
        strategies.append(("thumbnail_android", {**common, "skip_download": True, "writethumbnail": True, "extractor_args": {"youtube": {"player_client": ["android"]}}}))
        return strategies

    if mode == "audio":
        post = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": quality if quality.isdigit() else "320",
        }]
        strategies.append(("audio_best_ffmpeg", {**common, "format": "bestaudio/best", "postprocessors": post if download else []}))
        strategies.append(("audio_android_client", {**common, "format": "ba/b", "extractor_args": {"youtube": {"player_client": ["android", "web"]}}, "postprocessors": post if download else []}))
        strategies.append(("audio_fallback_any", {**common, "format": "worstaudio/best"}))
        return strategies

    strategies.append((
        f"video_hd_{quality}",
        {
            **common,
            "format": f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]/best",
            "merge_output_format": "mp4",
        },
    ))
    strategies.append((
        "video_android_bypass",
        {
            **common,
            "format": "best[ext=mp4]/best",
            "extractor_args": {"youtube": {"player_client": ["android", "ios"]}},
        },
    ))
    strategies.append((
        "video_tv_embedded",
        {
            **common,
            "format": "bv*+ba/b",
            "extractor_args": {"youtube": {"player_client": ["tv_embedded", "web"]}},
        },
    ))
    strategies.append((
        "video_universal_any",
        {
            **common,
            "format": "b/best",
        },
    ))
    return strategies

@app.route("/")
def index():
    return send_from_directory("www", "index.html")

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "online", "app": "AS ANAMUL Downloader", "engine": "auto-fallback"})

@app.route("/api/info", methods=["POST"])
def get_info():
    data = request.get_json(force=True)
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "লিংক প্রদান করুন"}), 400

    last_err = ""
    for name, opts in build_strategies("video", "1080", "%(title).60s.%(ext)s", download=False):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                preview_url = ""
                for f in info.get("formats", []):
                    if f.get("vcodec") != "none" and f.get("acodec") != "none" and f.get("ext") == "mp4" and f.get("url"):
                        preview_url = f["url"]
                if not preview_url:
                    preview_url = info.get("url", "")
                return jsonify({
                    "title": info.get("title", "Unknown Media"),
                    "thumbnail": info.get("thumbnail", ""),
                    "preview_url": preview_url,
                    "duration": info.get("duration", 0),
                    "uploader": info.get("uploader", info.get("channel", "Unknown")),
                    "extractor": info.get("extractor_key", "Social Media"),
                    "strategy": name,
                })
        except Exception as e:
            last_err = str(e)
            continue

    return jsonify({"error": f"সব স্ট্র্যাটেজি ব্যর্থ হয়েছে: {last_err}"}), 500

@app.route("/api/download", methods=["POST"])
def download_media():
    data = request.get_json(force=True)
    url = data.get("url", "").strip()
    mode = data.get("format", "video")
    quality = str(data.get("quality", "1080"))

    if not url:
        return jsonify({"error": "লিংক প্রদান করুন"}), 400

    last_err = ""
    for name, opts in build_strategies(mode, quality, "", download=True):
        tmpdir = tempfile.mkdtemp()
        opts["outtmpl"] = os.path.join(tmpdir, "%(title).60s.%(ext)s")
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if mode == "picture":
                    files = [
                        os.path.join(tmpdir, f)
                        for f in os.listdir(tmpdir)
                        if os.path.splitext(f)[1].lower() in (".jpg", ".jpeg", ".png", ".webp")
                    ]
                    if not files:
                        raise RuntimeError("ছবি পাওয়া যায়নি")
                    resp = send_file(files[0], as_attachment=True)
                    resp.headers["X-Fallback-Strategy"] = name
                    return resp

                filename = ydl.prepare_filename(info)
                if mode == "audio":
                    mp3_path = os.path.splitext(filename)[0] + ".mp3"
                    if os.path.exists(mp3_path):
                        filename = mp3_path
                else:
                    mp4_path = os.path.splitext(filename)[0] + ".mp4"
                    if os.path.exists(mp4_path):
                        filename = mp4_path

                if not os.path.exists(filename):
                    candidates = [os.path.join(tmpdir, f) for f in os.listdir(tmpdir)]
                    if candidates:
                        filename = candidates[0]

                resp = send_file(filename, as_attachment=True)
                resp.headers["X-Fallback-Strategy"] = name
                return resp
        except Exception as e:
            last_err = str(e)
            continue

    return jsonify({"error": f"অটো-ফলব্যাক ব্যর্থ: {last_err}"}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
