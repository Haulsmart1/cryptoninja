# Crypto Ninja mobile build review

This Cordova project opens the existing Next.js app on loopback. The iOS target uses the planned explicit ID `app.cryptoninja.ios`. Registration is unverified. Android uses the local identifier `invalid.example.cryptoninja.review`. Neither binary is configured for store distribution. No financial credentials or signing material are needed for the review.

Install Node 22. From apps/web run npm ci, then start the local site:

    NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321 NEXT_PUBLIC_SUPABASE_ANON_KEY=local-review-key npm run dev -- --hostname 127.0.0.1 --port 3000

From apps/mobile run npm ci --ignore-scripts. On Android use JDK 17, Android SDK 36, build tools 36.0.0 and Gradle 8.14.2. Run npm run android, install the debug APK and run adb reverse tcp:3000 tcp:3000. On macOS use Xcode 26.2 and run npm run ios. Install the resulting simulator app into a booted iOS simulator on the same Mac. Open Crypto Ninja Review and tap Open Crypto Ninja to reach the local home page. The inert authentication settings support signed-out review only.

The pull request workflow has one worker per platform. It produces an Android debug APK and an iOS Simulator app. Store identity, distribution signing, real account acceptance and store-specific functionality require separate verification.
