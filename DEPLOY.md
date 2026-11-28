# Going live

Orange runs on four services, all free to start:

| Part | Service | Cost |
|---|---|---|
| Database | MongoDB Atlas | Free tier |
| Photo and video uploads | Cloudinary | Free tier |
| Backend API | Render | Free plan |
| Frontend website | Vercel | Free (Hobby) |

On Render's free plan the backend sleeps after 15 minutes with no visitors, and the next visit takes about a minute to wake it. When you have regular users, switch the service to the Starter plan (about US$7 a month) in Render under **Settings → Instance Type**. Nothing else changes.

Do the steps in order. It takes about an hour, most of it waiting for accounts.

## 1. Database: MongoDB Atlas

1. Sign up at https://www.mongodb.com/cloud/atlas and create a free **M0** cluster. Pick the **Mumbai** region.
2. **Database Access** → add a user with a long random password.
3. **Network Access** → add `0.0.0.0/0`. Render's free outbound IPs change, so this is the usual setting; the password protects the database.
4. **Connect** → **Drivers** → copy the `mongodb+srv://...` string and put your password in it. This is your `MONGO_URL`.

## 2. Uploads: Cloudinary

1. Sign up at https://cloudinary.com (free plan).
2. On the **Dashboard** (or **Settings → API Keys**), copy the **API environment variable**. It starts with `cloudinary://`. This is your `CLOUDINARY_URL`.

## 3. Backend: Render

1. Sign up at https://render.com with GitHub.
2. **New** → **Blueprint** → pick `orangeappescrowversion`. Render reads `render.yaml` from the repo.
3. It asks for the values marked secret. Fill in:
   - `MONGO_URL`: from step 1.
   - `CLOUDINARY_URL`: from step 2.
   - `FRONTEND_URL` and `CORS_ORIGINS`: leave as `https://placeholder.example` for now; you update them after step 4.
   - `BACKEND_PUBLIC_URL`: leave as `https://placeholder.example` for now.
   - Razorpay and Instagram: leave empty for now (see steps 5 and 6).
   - `ANTHROPIC_API_KEY`: optional. Without it the Growth Assistant plans with rules.
4. Click **Apply**. When it's live, copy the service address (`https://orange-api-xxxx.onrender.com`).
5. In the service's **Environment** tab, set `BACKEND_PUBLIC_URL` to that address and `INSTAGRAM_REDIRECT_URI` to `<that address>/api/auth/instagram/callback`.
6. Open `<that address>/api/health`. It should say `{"status":"ok"}`. If it doesn't, it says in plain words what's wrong with the database and how to fix it.

`JWT_SECRET` is generated for you. Never change it after launch, or everyone gets logged out.

If the service won't start, open **Logs**. Orange refuses to start in production with unsafe settings and lists exactly which ones to fix.

## 4. Frontend: Vercel

1. Sign up at https://vercel.com with GitHub.
2. **Add New** → **Project** → import `orangeappescrowversion`.
3. Set **Root Directory** to `frontend`. Vercel reads `frontend/vercel.json` for the build settings.
4. Under **Environment Variables** add:
   - `REACT_APP_BACKEND_URL`: the Render address from step 3.
   - `REACT_APP_COMPANY_NAME`: your registered business name.
   - `REACT_APP_CONTACT_EMAIL`: a support email you check.
   - `REACT_APP_COMPANY_ADDRESS`: your business address.
5. **Deploy**. Copy the site address (`https://orange-xxxx.vercel.app`, or your own domain once added).
6. Back in Render, set `FRONTEND_URL` and `CORS_ORIGINS` to that address. Render redeploys by itself.

## 5. Make yourself admin

1. Sign up on the live site with your own email.
2. In Atlas → **Browse Collections** → `orange` → `users`, find your user and set `isAdmin` to `true`.

The admin account handles disputes. There is no demo data and no demo passwords in production.

## 6. Payments: Razorpay

Live payments stay off until this is done. Orange will not use simulated payments in production.

1. In Razorpay, complete **account activation** (KYC). Razorpay checks that your site has Terms, Privacy, Refunds and Contact pages; they are at `/terms`, `/privacy`, `/refunds` and `/contact`.
2. Switch to **Live Mode** → **API Keys** → generate keys. Put them in Render as `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
3. **Webhooks** → add `<Render address>/api/payments/razorpay/webhook` with events `payment.captured`, `payment.failed` and `order.paid`. Put the webhook secret in Render as `RAZORPAY_WEBHOOK_SECRET`.
4. To pay creators out automatically, ask Razorpay to enable **Route**, then onboard each creator as a linked account.

## 7. Instagram login (optional)

Creators can use Orange without it, but their profiles show as unverified.

1. Create an app at https://developers.facebook.com with **Instagram API with Instagram Login**.
2. Add the redirect URI `<Render address>/api/auth/instagram/callback`.
3. Put the app ID and secret in Render as `INSTAGRAM_APP_ID` and `INSTAGRAM_APP_SECRET`.
4. Meta needs to review the app before people outside your test users can connect.

## 8. Before you tell anyone

- [ ] `/api/health` says ok.
- [ ] Sign up as a business and as a creator on the live site.
- [ ] Do one real ₹1 to ₹10 collaboration with Razorpay live keys, through to payout.
- [ ] Open a tracking link and redeem its code.
- [ ] Read `/terms`, `/privacy` and `/refunds` and change anything that doesn't match how you run Orange. They are a starting point, not legal advice.
- [ ] In Atlas, turn on backups (paid tiers) or export the data regularly.

## What's protected

- The server won't start in production with a weak `JWT_SECRET`, the demo seed on, simulated payments, a local database, or non-https addresses.
- Login (10 a minute), sign-up (5 a minute), code redemption (30 a minute) and Growth Assistant runs (10 an hour) are limited per IP.
- Repeat visits to a tracking link from the same phone count once per 30 minutes.
- Security headers on every response; the API docs pages are hidden in production.
- Uploads go to Cloudinary, so they survive restarts and deploys. The server won't start in production without somewhere safe to keep them.

The rate limits are counted in memory, so keep the backend at one instance. If you ever scale to several, move them to Redis first.
