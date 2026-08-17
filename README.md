
# AI Auto Clipper — Web App

Web app Streamlit yang menerima satu URL YouTube dan membuat beberapa kandidat clip vertikal.

## Alur
URL YouTube → metadata → subtitle → AI ranking → download sumber → render 9:16 → preview → MP4/ZIP.

## Jalankan lokal

Install:
- Python 3.10+
- FFmpeg

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy ke Streamlit Community Cloud

1. Buat repository GitHub.
2. Upload:
   - app.py
   - requirements.txt
   - packages.txt
   - .streamlit/config.toml
3. Buat app baru di Streamlit Community Cloud.
4. Set main file ke `app.py`.
5. Masukkan OpenAI API key pada sidebar saat aplikasi berjalan.

## Batasan penting
- "Video yang pasti viral" tidak bisa diprediksi secara pasti.
- Ranking AI memakai transcript dan sinyal struktur konten.
- Jika video tidak menyediakan subtitle yang dapat diambil, versi ini menggunakan fallback.
- Untuk versi produksi yang lebih kuat, tambahkan transkripsi Whisper, scene detection,
  face/reaction detection, word-level captions, animated subtitle templates, smart reframing,
  dan analytics milik akun sendiri.

## Hak cipta
Gunakan hanya video yang Anda miliki atau yang Anda punya izin untuk mengunduh, mengedit,
dan mempublikasikannya. Pastikan penggunaan sesuai ketentuan platform yang berlaku.
