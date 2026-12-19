import { useEffect } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Authenticator, ThemeProvider, useAuthenticator, type Theme } from "@aws-amplify/ui-react";
import "@aws-amplify/ui-react/styles.css";
import { I18n } from "aws-amplify/utils";
import { USE_MOCKS } from "@/api/client";
import { Toran } from "@/components/brand/Toran";
import { translate, useLang, type Lang } from "@/i18n";
import { LanguageSwitch } from "@/i18n/LanguageSwitch";

// The sign-in box in brand colours (contract 11.5).
const theme: Theme = {
  name: "shaadi-sorted",
  tokens: {
    colors: {
      primary: {
        10: { value: "#FFF8EE" }, 20: { value: "#F6EAD6" }, 40: { value: "#C98AA0" },
        60: { value: "#9B2C52" }, 80: { value: "#7A1F3D" }, 90: { value: "#5C1630" }, 100: { value: "#3F0F21" },
      },
    },
    radii: { small: { value: "0.5rem" }, medium: { value: "0.75rem" } },
    components: {
      authenticator: { router: { borderWidth: { value: "0" }, boxShadow: { value: "0 1px 3px rgb(0 0 0 / 0.12)" } } },
      tabs: { item: { _active: { color: { value: "#7A1F3D" }, borderColor: { value: "#7A1F3D" } } } },
    },
  },
};

// The sign-in box is Amplify's: it takes its words from Amplify's own dictionary.
const AUTH_WORDS = (lang: Lang) => ({
  Email: translate(lang, "login.email"),
  "Enter your Email": translate(lang, "login.email"),
  Password: translate(lang, "login.password"),
  "Enter your Password": translate(lang, "login.password"),
  "Sign in": translate(lang, "login.signIn"),
  "Sign In": translate(lang, "login.signIn"),
  "Forgot your password?": translate(lang, "login.forgot"),
});
for (const lang of ["hi", "te"] as const) I18n.putVocabulariesForLanguage(lang, AUTH_WORDS(lang));

function SignedInRedirect({ to }: { to: string }) {
  const { authStatus } = useAuthenticator((ctx) => [ctx.authStatus]);
  const navigate = useNavigate();
  useEffect(() => {
    if (authStatus === "authenticated") navigate(to, { replace: true });
  }, [authStatus, navigate, to]);
  return null;
}

export default function Login() {
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/events";
  const { t, lang } = useLang();
  I18n.setLanguage(lang);
  if (USE_MOCKS) return <Navigate to={from} replace />;

  return (
    <main className="relative flex min-h-screen flex-col items-center justify-center gap-6 bg-cream px-4 py-14">
      <Toran height={52} className="absolute inset-x-0 top-0" />
      <LanguageSwitch />
      <header className="text-center">
        <p className="font-display text-3xl font-bold text-maroon"><span aria-hidden>🪔</span> Shaadi Sorted</p>
        <h1 className="mt-3 font-display text-4xl font-bold leading-tight text-gray-900 sm:text-5xl">{t("app.tagline")}</h1>
        <p className="mt-2 text-lg text-gray-700">{t("app.subline")}</p>
      </header>
      <ThemeProvider theme={theme}>
        <Authenticator.Provider>
          <Authenticator key={lang} loginMechanisms={["email"]} hideSignUp={import.meta.env.VITE_ALLOW_SIGNUP !== "true"} />
          <SignedInRedirect to={from} />
        </Authenticator.Provider>
      </ThemeProvider>
      <p className="max-w-sm text-center text-sm text-gray-600">
        {t("login.guestNote")}
      </p>
    </main>
  );
}
