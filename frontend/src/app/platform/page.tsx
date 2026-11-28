"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Button } from "../../components/ui/button";
import { Home } from "lucide-react";
import { AuthForm } from "../../components/auth";
import { SessionManager } from "@/src/services/SessionManager";

// Sign-in page for the platform console owner (internally the super_admin
// role). Same login API as /login, but only a console owner gets through,
// and it always lands on the tenant list.
export default function PlatformLoginPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const session = new SessionManager();
    const user = session.getUser();
    if (session.isSessionValid() && user?.userRole === "super_admin") {
      router.replace("/admin/tenants");
      return;
    }
    // A leftover tenant session must not get in the way of a console sign-in.
    if (session.isSessionValid()) {
      session.clearSession();
    }
    setReady(true);
  }, [router]);

  const handleLoginSuccess = () => {
    const session = new SessionManager();
    const user = session.getUser();
    if (user?.userRole === "super_admin") {
      router.push("/admin/tenants");
      return;
    }
    session.clearSession();
    setError(
      "This sign-in is for the platform console owner only. Use the normal sign-in for your business account.",
    );
    setFormKey((k) => k + 1);
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-indigo-50 to-purple-50">
      <div className="absolute top-4 left-4">
        <Link href="/">
          <Button variant="outline" className="gap-2">
            <Home className="h-4 w-4" />
            Home
          </Button>
        </Link>
      </div>

      <div className="pt-24 text-center">
        <h1 className="text-2xl font-semibold text-gray-900">
          Platform console
        </h1>
        <p className="mt-1 text-sm text-gray-600">
          Sign in as the console owner to manage tenants.
        </p>
        {error && (
          <p role="alert" className="mt-3 text-sm text-red-600">
            {error}
          </p>
        )}
      </div>

      {ready && (
        <AuthForm key={formKey} mode="login" onSuccess={handleLoginSuccess} />
      )}
    </div>
  );
}
