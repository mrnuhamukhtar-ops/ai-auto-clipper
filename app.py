
import os, re, json, shutil, subprocess, tempfile, zipfile
from pathlib import Path

import streamlit as st
import yt_dlp

try:
    from openai import OpenAI
except Exception:
    OpenAI = None

st.set_page_config(page_title="AI Auto Clipper", page_icon="🎬", layout="wide")

st.markdown("""
<style>
.block-container {max-width: 1180px; padding-top: 2rem;}
.hero {padding: 1.2rem 1.4rem; border-radius: 18px; background: rgba(127,127,127,.08); margin-bottom: 1rem;}
.small {opacity:.7; font-size:.9rem;}
</style>
""", unsafe_allow_html=True)

st.title("🎬 AI Auto Clipper")
st.markdown('<div class="hero"><h3>1 link YouTube → AI pilih momen → otomatis edit → siap download</h3><div class="small">Dirancang untuk Shorts, TikTok, dan Reels.</div></div>', unsafe_allow_html=True)

with st.sidebar:
    st.header("⚙️ Pengaturan")
    api_key = st.text_input("OpenAI API Key", type="password", help="Diperlukan untuk analisis AI. Key hanya dipakai selama sesi ini.")
    model = st.selectbox("Model analisis", ["gpt-4o-mini", "gpt-4.1-mini"], index=0)
    n_clips = st.slider("Jumlah clip", 1, 10, 5)
    clip_len = st.slider("Durasi clip (detik)", 20, 60, 35)
    st.caption("Gunakan video yang Anda miliki atau yang Anda punya izin untuk mengunduh dan mengedit.")

url = st.text_input("🔗 Tempel link YouTube", placeholder="https://www.youtube.com/watch?v=...")

def run(cmd):
    p=subprocess.run(cmd,capture_output=True,text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-2500:])
    return p.stdout

def clean(s):
    return re.sub(r"[^A-Za-z0-9_-]+","_",s)[:70]

def get_info(url):
    opts={"quiet":True,"no_warnings":True,"skip_download":True,"noplaylist":True}
    with yt_dlp.YoutubeDL(opts) as y:
        return y.extract_info(url,download=False)

def download_source(url, work):
    out = str(work / "source.%(ext)s")

    opts = {
        "format": "bv*[height<=720]+ba/b[height<=720]/b",
        "outtmpl": out,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": False,
        "no_warnings": False,
        "extractor_args": {
            "youtube": {
                "player_client": ["web_embedded"]
            }
        }
    }

    with yt_dlp.YoutubeDL(opts) as y:
        y.download([url])

    candidates = [
        p for p in work.glob("source.*")
        if p.suffix.lower() in [".mp4", ".mkv", ".webm", ".mov"]
    ]

    if not candidates:
        raise RuntimeError("Video tidak ditemukan setelah proses download.")

    return candidates[0]

def subtitles(url,work):
    out=str(work/"sub")
    opts={
        "skip_download":True,
        "writesubtitles":True,
        "writeautomaticsub":True,
        "subtitleslangs":["id","en"],
        "subtitlesformat":"vtt",
        "outtmpl":out,
        "noplaylist":True,
        "quiet":True,
        "no_warnings":True
    }
    try:
        with yt_dlp.YoutubeDL(opts) as y: y.download([url])
    except Exception: pass
    return list(work.glob("sub*.vtt"))

def parse_vtt(path):
    text=path.read_text(encoding="utf-8",errors="ignore")
    chunks=re.split(r"\n\s*\n",text)
    result=[]
    def ts(x):
        h,m,s=x.split(":")
        return int(h)*3600+int(m)*60+float(s)
    for c in chunks:
        m=re.search(r"(\d\d:\d\d:\d\d\.\d+)\s+-->\s+(\d\d:\d\d:\d\d\.\d+)",c)
        if not m: continue
        body=re.sub(r"<[^>]+>","",c[m.end():])
        body=re.sub(r"\s+"," ",body).strip()
        if body:
            result.append({"start":ts(m.group(1)),"end":ts(m.group(2)),"text":body})
    return result

def fallback_segments(duration,n,length):
    if not duration: return []
    starts=[0]
    if n>1:
        step=max(1,(duration-length)/(n-1))
        starts=[min(duration-length,i*step) for i in range(n)]
    return [{"start":s,"end":min(duration,s+length),"title":f"Highlight {i+1}","hook":"Highlight otomatis","reason":"Fallback karena transkrip tidak tersedia."} for i,s in enumerate(starts)]

def ai_select(cues,duration,n,length,api_key,model):
    if not api_key or OpenAI is None:
        return fallback_segments(duration,n,length), "AI belum diaktifkan; memakai fallback."

    # Compress transcript enough to keep request manageable.
    transcript="\n".join(f"[{c['start']:.1f}-{c['end']:.1f}] {c['text']}" for c in cues)
    transcript=transcript[:45000]
    client=OpenAI(api_key=api_key)
    prompt=f"""
You are a professional short-form video editor.
Analyze this YouTube transcript and select the {n} strongest standalone clips for TikTok,
YouTube Shorts and Instagram Reels.

Video duration: {duration:.1f} seconds.
Target clip duration: {length} seconds.

Choose moments with strong hooks, curiosity gaps, emotion, surprising facts, conflict,
humor, payoff, useful insight, or a clear beginning-to-payoff structure. Prefer moments
that can be understood without the rest of the video. Avoid intros, greetings, ads,
dead air, repeated points, and incomplete sentences.

Return ONLY valid JSON:
{{"clips":[
{{"start":number,"end":number,"title":"short title","hook":"opening hook","reason":"why it should retain viewers","score":0-100}}
]}}

Transcript:
{transcript}
"""
    resp=client.chat.completions.create(model=model,temperature=0.2,
        response_format={"type":"json_object"},
        messages=[{"role":"system","content":"Return strict JSON only."},{"role":"user","content":prompt}])
    data=json.loads(resp.choices[0].message.content)
    clips=data.get("clips",[])
    out=[]
    for c in clips[:n]:
        try:
            a=float(c["start"]); b=float(c["end"])
            if b<=a: continue
            a=max(0,a); b=min(duration,b)
            if b-a > length*1.5: b=a+length
            out.append({**c,"start":a,"end":b})
        except Exception: pass
    return out or fallback_segments(duration,n,length), "AI analysis selesai."

def render_clip(src,clip,out):
    start=clip["start"]; dur=clip["end"]-clip["start"]
    # Vertical crop. Scale to cover 1080x1920 and apply subtle sharpening.
    vf="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,unsharp=5:5:0.5:5:5:0"
    cmd=["ffmpeg","-y","-ss",str(start),"-i",str(src),"-t",str(dur),
         "-vf",vf,"-c:v","libx264","-preset","medium","-crf","20",
         "-c:a","aac","-b:a","160k","-movflags","+faststart",str(out)]
    run(cmd)

def make_srt(cues,clip,out):
    start=clip["start"]; end=clip["end"]
    selected=[c for c in cues if c["end"]>start and c["start"]<end]
    def stamp(x):
        x=max(0,x); h=int(x//3600); m=int(x%3600//60); s=int(x%60); ms=int((x-int(x))*1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    rows=[]
    for i,c in enumerate(selected,1):
        a=max(c["start"],start)-start; b=min(c["end"],end)-start
        rows += [str(i),f"{stamp(a)} --> {stamp(b)}",c["text"],""]
    out.write_text("\n".join(rows),encoding="utf-8")

if st.button("🚀 ANALISIS & BUAT SEMUA CLIP", type="primary", use_container_width=True):
    if not url.strip():
        st.error("Masukkan link YouTube.")
        st.stop()

    work=Path(tempfile.mkdtemp(prefix="ai_clipper_"))
    outdir=work/"clips"; outdir.mkdir()

    try:
        with st.status("Menyiapkan proses...",expanded=True) as status:
            st.write("🔎 Membaca metadata video...")
            info=get_info(url.strip())
            title=info.get("title","YouTube Video")
            duration=float(info.get("duration") or 0)
            st.write(f"**{title}** · {int(duration)//60}:{int(duration)%60:02d}")

            st.write("📝 Mengambil subtitle/transkrip...")
            subfiles=subtitles(url.strip(),work)
            cues=parse_vtt(subfiles[0]) if subfiles else []
            if not cues:
                st.warning("Subtitle tidak tersedia. Kandidat clip akan memakai fallback posisi.")
            else:
                st.write(f"Ditemukan {len(cues)} potongan subtitle.")

            st.write("🧠 Menganalisis hook, payoff, curiosity, humor, dan retention potential...")
            clips,msg=ai_select(cues,duration,n_clips,clip_len,api_key,model)
            st.write(msg)

            st.write("⬇️ Mengambil video sumber...")
            src=download_source(url.strip(),work)

            results=[]
            for i,c in enumerate(clips,1):
                c["start"]=max(0,min(float(c["start"]),duration))
                c["end"]=max(c["start"]+1,min(float(c["end"]),duration))
                p=outdir/f"clip_{i:02d}.mp4"
                render_clip(src,c,p)
                s=outdir/f"clip_{i:02d}.srt"
                if cues: make_srt(cues,c,s)
                results.append((p,c))

            bundle=work/f"{clean(title)}_AI_Clips.zip"
            with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
                for p in outdir.iterdir(): z.write(p,p.name)

            status.update(label="✅ Semua clip selesai dibuat!",state="complete")

        st.success(f"{len(results)} clip siap.")
        for i,(p,c) in enumerate(results,1):
            with st.container(border=True):
                st.subheader(f"{i}. {c.get('title','AI Clip')}")
                st.caption(f"⏱ {int(c['start'])//60:02d}:{int(c['start'])%60:02d} → {int(c['end'])//60:02d}:{int(c['end'])%60:02d} · Score {c.get('score','—')}/100")
                if c.get("hook"): st.write("**Hook:**",c["hook"])
                if c.get("reason"): st.write("**Alasan:**",c["reason"])
                st.video(p.read_bytes())
                st.download_button("⬇️ Download MP4",p.read_bytes(),
                                   file_name=f"{clean(title)}_clip_{i:02d}.mp4",
                                   mime="video/mp4",use_container_width=True,key=f"d{i}")

        st.download_button("📦 Download semua clip (ZIP)",bundle.read_bytes(),
                           file_name=bundle.name,mime="application/zip",
                           use_container_width=True)
    except Exception as e:
        st.error(f"Proses gagal: {e}")
        st.caption("Pastikan FFmpeg terpasang, URL dapat diakses, dan API key valid jika AI digunakan.")

st.divider()
st.caption("Catatan: skor adalah estimasi potensi retention, bukan jaminan viral. Gunakan hanya konten yang Anda miliki atau yang Anda punya izin untuk mengunduh dan mengedit.")
