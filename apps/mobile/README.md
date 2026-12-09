# Crypto Ninja mobile build review

This Cordova project opens the existing Next.js app on loopback. The iOS target uses the planned explicit ID `app.cryptoninja.ios`. Registration is unverified. Android uses the local identifier `invalid.example.cryptoninja.review`. Neither binary is configured for store distribution. No financial credentials or signing material are needed for the review.

Install Node 22. From apps/web run npm ci, then start the local site:

    NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321 NEXT_PUBLIC_SUPABASE_ANON_KEY=local-review-key npm run dev -- --hostname 127.0.0.1 --port 3000

From apps/mobile run npm ci --ignore-scripts. On Android use JDK 17, Android SDK 36, build tools 36.0.0 and Gradle 8.14.2. Run npm run android, install the debug APK and run adb reverse tcp:3000 tcp:3000. On macOS use Xcode 26.2 and run npm run ios. Install the resulting simulator app into a booted iOS simulator on the same Mac. Open Crypto Ninja Review and tap Open Crypto Ninja to reach the local home page. The inert authentication settings support signed-out review only.

The pull request workflow has one worker per platform. It produces an Android debug APK and an iOS Simulator app. Store identity, distribution signing, real account acceptance and store-specific functionality require separate verification.

## Offline device QA

The device builds package a locally generated journal entry from the existing PaperExecutor with fixed simulated inputs. Open “View simulated fill” to inspect its quantity, price and value. The bundled entry has no scripts, account forms or outbound connections. The unsigned Android AAB uses app.cryptoninja.android. The unsigned iPhoneOS archive and simulator build use app.cryptoninja.ios. The original Android debug APK still requires the review server.

The PR jobs compile these candidates without signing credentials. The Actions artifacts containing the device candidates are CMS-encrypted to the QA recipient. On the authorized QA computer, decrypt the extracted .cms file with OpenSSL CMS using the matching local recipient key. This encryption is independent of Apple and Play signing. Future sign-off requires an existing profile and signing identity matching Crypto Ninja on Apple, or the registered upload key on Play. This offline candidate exercises a simulated journal entry only.
