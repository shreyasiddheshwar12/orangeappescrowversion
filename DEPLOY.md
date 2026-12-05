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
   - `ANTHROPIC_API_KEY`: optional. Without it the Growth Assistant plans with rules and the Ask Orange genie answers from written rules.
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

Orange never uses simulated payments in production. Start with **test keys**: everything works end to end and no real money moves.

**Test mode (today, no KYC needed)**

1. Sign up at https://dashboard.razorpay.com. Make sure the toggle at the top says **Test Mode**.
2. **Account & Settings** → **API Keys** → **Generate Test Key**. Copy the Key ID (starts with `rzp_test_`) and the Key Secret. The secret is shown only once.
3. In Render → your service → **Environment**, add `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`, and set `PAYMENT_PROVIDER` to `razorpay`. Save; Render redeploys.
4. **Account & Settings** → **Webhooks** → **Add New Webhook**:
   - Webhook URL: `<Render address>/api/payments/razorpay/webhook`
   - Secret: type any long random text and also save it in Render as `RAZORPAY_WEBHOOK_SECRET`
   - Active events: `payment.captured`, `payment.failed`, `order.paid`
5. Try it: as a business, send a request to a creator; as the creator, accept; as the business, press **Pay**. In the Razorpay window pick **Card** and use `4111 1111 1111 1111`, any future expiry, any CVV, any name, and press **Success** on the test bank page. Or pick **UPI** and enter `success@razorpay`.
6. The collaboration moves to Paid, chat unlocks, and the payment shows under **Transactions** in Razorpay.

**Live mode (real money)**

1. Complete **account activation** (KYC). Razorpay checks that your site has Terms, Privacy, Refunds and Contact pages; they are at `/terms`, `/privacy`, `/refunds` and `/contact`.
2. Switch to **Live Mode**, generate live keys, and replace the two keys in Render. Add the same webhook again in Live Mode (webhooks are separate per mode).
3. Creator payouts: until Razorpay enables **Route** for your account, completed collaborations show "payout pending" and you pay the creator yourself from the Razorpay balance. Once Route is on, onboard each creator as a linked account and payouts release automatically.

## 7. Instagram: connect, stats and media kit

Creators connect their Instagram so brands see real numbers: followers, engagement rate, average likes and reel views, 28-day reach, audience cities, ages and gender, and top posts. Orange reads these from Instagram's official API, with the creator's permission. The creator's account must be a **Business** or **Creator** account (Instagram app → Settings → Account type and tools → Switch to professional account).

**Create the Meta app (about 15 minutes)**

1. Go to https://developers.facebook.com → **My Apps** → **Create App**. Use case: **Manage messaging & content on Instagram**. Name it "Orange".
2. In the app, open **Use cases** → **Customize** on the Instagram use case → **API setup with Unified login**.
3. If it asks for a **business portfolio**, click **+ Business portfolio** and create one (free). Use a specific name such as "Orange Collabs India"; Meta rejects single common words.
4. Step **1. Configure your app** → **Create new configuration**. Choose **Instagram account** as the asset (skip the ad account) and make sure **instagram_basic** and **instagram_manage_insights** are among the permissions. Save and copy the **Configuration ID**.
5. Under **Redirect URL**, paste `<Render address>/api/auth/instagram/callback` and press **Save**.
6. **App settings** → **Basic**: copy the **App ID** and **App secret**. Set Privacy Policy URL to `<Vercel address>/privacy`, Terms of Service URL to `<Vercel address>/terms`, and User data deletion to `<Vercel address>/contact`. Save.
7. In Render → **Environment**, add `META_APP_ID`, `META_APP_SECRET` and `META_LOGIN_CONFIG_ID`. Save; Render redeploys.

Older Meta apps that still show **API setup with Instagram login** can instead set `INSTAGRAM_APP_ID` and `INSTAGRAM_APP_SECRET` (the Instagram app ID and secret from that page). If the `META_*` values are set, Orange uses Unified login.

**Test it with your own account (works straight away)**

1. In the Meta app → **App roles** → **Roles** → **Add People** → **Instagram Tester**, and enter the Instagram username.
2. On that Instagram account, open instagram.com → **Settings** → **Apps and websites** → **Tester invites** → **Accept**.
3. Log in to Orange as that creator → dashboard → **Connect Instagram** → allow. About a minute later the Instagram card on the dashboard shows the numbers. Press **Refresh** any time.

**Open it to every creator**

While the app is in Development mode only testers can connect. To let anyone connect, in the Meta app go to **App Review** → **Permissions and features**, request `instagram_basic` and `instagram_manage_insights`, complete **Business verification**, and record the short screen video Meta asks for (connect Instagram, then show the media kit). Approval usually takes a few days. Then switch the app to **Live**.

Audience cities, ages and gender only appear for accounts with 100+ followers, and reach and views need the insights permission. Until those are available the media kit says what's missing instead of guessing.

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
