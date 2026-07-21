import Link from "next/link";

export default function HomePage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-6">
      <div className="text-center">
        <p className="mb-3 text-sm font-semibold uppercase tracking-[0.3em] text-sky-400">
          AI evaluation and annotation
        </p>
        <h1 className="text-4xl font-bold tracking-tight sm:text-6xl">
          RubricFlow Enterprise
        </h1>
        <Link
          href="/login"
          className="mt-8 inline-flex rounded-md bg-sky-500 px-5 py-2.5 font-semibold text-slate-950 hover:bg-sky-400"
        >
          Sign in
        </Link>
      </div>
    </main>
  );
}
