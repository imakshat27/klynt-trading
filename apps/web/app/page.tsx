import { Logo } from "@/components/logo";
import { SignIn } from "@/components/sign-in";

/**
 * The public entry point. The heading is rendered on the server (the deploy smoke test checks
 * for it); the form is a client component that decides between "sign in" and "first-run setup".
 */
export default function Home() {
  return (
    <main className="relative grid min-h-screen place-items-center overflow-hidden px-5 py-12">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-[42vh] bg-[radial-gradient(60%_100%_at_50%_0%,var(--accent-soft),transparent)]"
      />
      <div className="relative w-full max-w-[25rem]">
        <div className="mb-8 flex flex-col items-center gap-4 text-center">
          <Logo className="size-11" />
          <div>
            <h1 className="text-3xl font-bold tracking-tight">Klynt</h1>
            <p className="mt-1.5 text-[0.95rem] text-muted">Your self-hosted trading workspace</p>
          </div>
        </div>
        <SignIn />
      </div>
    </main>
  );
}
