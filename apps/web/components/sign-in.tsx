"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Api, ApiError } from "@/lib/api";

import { Button, Field, Input } from "./ui";

export function SignIn() {
  const router = useRouter();
  const [mode, setMode] = useState<"loading" | "login" | "setup">("loading");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // Already signed in? Go straight to the workspace.
    Api.me()
      .then(() => router.replace("/overview"))
      .catch(() =>
        Api.setupStatus()
          .then((s) => setMode(s.needs_setup ? "setup" : "login"))
          .catch(() => {
            setMode("login");
            setError("Can't reach the Klynt server. Check that the API is running.");
          }),
      );
  }, [router]);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const email = String(form.get("email") ?? "");
    const password = String(form.get("password") ?? "");
    setBusy(true);
    setError(null);
    try {
      if (mode === "setup") {
        await Api.setup({
          email,
          password,
          workspace_name: String(form.get("workspace") || "My workspace"),
          setup_token: String(form.get("token") ?? "") || undefined,
        });
      } else {
        await Api.login(email, password);
      }
      router.replace("/overview");
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        const mins = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
        setError(`Too many attempts. Try again in ${mins} minute${mins === 1 ? "" : "s"}.`);
      } else if (err instanceof ApiError && err.status === 409) {
        setMode("login");
        setError("Setup is already complete. Sign in with the admin account.");
      } else {
        setError((err as Error).message);
      }
      setBusy(false);
    }
  }

  if (mode === "loading") {
    return <div className="h-72 animate-pulse rounded-3xl bg-panel" aria-label="Loading" />;
  }

  const setup = mode === "setup";
  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-3xl border border-line-soft bg-panel p-6 shadow-[var(--shadow)] sm:p-7"
    >
      <div>
        <h2 className="text-lg font-semibold tracking-tight">{setup ? "Create the admin account" : "Sign in"}</h2>
        {setup ? (
          <p className="mt-1 text-sm text-muted">
            First run. You start with a paper account, so nothing here touches real money.
          </p>
        ) : null}
      </div>

      <Field label="Email">
        <Input name="email" type="email" autoComplete="email" required autoFocus />
      </Field>
      <Field label="Password" hint={setup ? "At least 10 characters" : undefined}>
        <Input
          name="password"
          type="password"
          autoComplete={setup ? "new-password" : "current-password"}
          minLength={setup ? 10 : undefined}
          required
        />
      </Field>
      {setup ? (
        <>
          <Field label="Workspace name">
            <Input name="workspace" placeholder="My workspace" />
          </Field>
          <Field label="Setup token" hint="From the server's .env">
            <Input name="token" type="password" autoComplete="off" />
          </Field>
        </>
      ) : null}

      {error ? (
        <p role="alert" className="rounded-2xl bg-danger/12 px-4 py-2.5 text-sm text-danger">
          {error}
        </p>
      ) : null}

      <Button type="submit" tone="primary" size="lg" busy={busy} className="mt-1">
        {setup ? "Create account" : "Sign in"}
      </Button>
    </form>
  );
}
