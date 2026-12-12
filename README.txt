LOCAL MARKET - phone se deploy karne ki guide (Render, free)

FILES (sab ek hi folder mein, koi subfolder nahi): main.py, requirements.txt, index.html, manifest.json, sw.js, icon-192.png, icon-512.png

STEP 1 - GitHub: github.com par free account banao -> New repository (naam: local-market) -> "uploading an existing file" -> sabhi 7 files upload karo -> Commit.
STEP 2 - Render: render.com par GitHub se sign in -> New + -> Web Service -> apni repo chuno.
   Runtime: Python 3 | Build Command: pip install -r requirements.txt
   Start Command: uvicorn main:app --host 0.0.0.0 --port $PORT
   Create Web Service dabao. 3-5 minute baad aapko https://....onrender.com link milega.
STEP 3 - Phone mein install: Chrome mein wo link kholo -> menu (3 dots) -> "Add to Home screen" / "Install app".
STEP 4 - Play Store (baad mein): pwabuilder.com par apna link daalo -> Android package banao. Google Play developer account chahiye (US$25 one-time).

ZARURI BAATEIN
- Render ka FREE plan data save nahi rakhta: restart ya redeploy par database aur photos mit jaate hain, aur 15 minute idle ke baad pehli request dheemi hoti hai. Sirf testing ke liye theek hai.
- Asli use ke liye paid instance + Disk lagao (Render par Disk paid plan mein hoti hai) aur Environment Variable DATA_DIR=/var/data set karo (disk ka mount path wahi rakhna).
- Plans (Rs 99/499/999/5999) aur ad (Rs 49) ka checkout abhi simulated hai. main.py mein /api/plan ki jagah Razorpay jodna padega.
- Google Play subscription ke liye apni billing policy lagu kar sakta hai, publish se pehle check karo.
