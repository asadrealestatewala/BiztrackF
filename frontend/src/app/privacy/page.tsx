import type { Metadata } from "next";
import { MarketingPageShell } from "@/src/components/marketing/MarketingPageShell";
import { COMPANY_REGISTRATION } from "@/src/constants/companyRegistration";

export const metadata: Metadata = {
  title: "Privacy Policy - BizTrack UK LTD",
  description:
    "How BizTrack UK LTD collects, uses and protects personal data in the BizTrack web and mobile apps.",
};

const LAST_UPDATED = "30 November 2026";

function Section({
  id,
  title,
  children,
}: {
  id?: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section id={id} className="mt-8 scroll-mt-24">
      <h2 className="text-xl font-semibold text-slate-900">{title}</h2>
      <div className="mt-3 space-y-3 leading-relaxed text-slate-600">
        {children}
      </div>
    </section>
  );
}

export default function PrivacyPage() {
  const email = COMPANY_REGISTRATION.supportEmail;
  return (
    <MarketingPageShell>
      <h1 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl">
        Privacy Policy
      </h1>
      <p className="mt-2 text-sm text-slate-500">Last updated: {LAST_UPDATED}</p>

      <Section title="Who we are">
        <p>
          BizTrack is provided by {COMPANY_REGISTRATION.registeredCompany}, a
          company registered in England (company number{" "}
          {COMPANY_REGISTRATION.companyNumber}). Our registered office is{" "}
          {COMPANY_REGISTRATION.registeredOfficeAddress}. This policy covers
          the BizTrack website (biztrack.uk) and the BizTrack Android app.
        </p>
        <p>
          BizTrack is a business management platform used by workshops,
          clinics, shops, agencies and charities. Each business that uses
          BizTrack (a &quot;workspace&quot;) decides what information about its own
          customers, patients, staff and clients is stored. For that
          information the business is the data controller and we act as its
          processor. For account, billing and service data about the people who
          sign in to BizTrack, we are the controller.
        </p>
      </Section>

      <Section title="What we collect">
        <ul className="list-disc space-y-1 pl-5">
          <li>
            <strong>Account details:</strong> name, email address, phone number,
            role and a securely hashed password.
          </li>
          <li>
            <strong>Business records you enter:</strong> customers, leads,
            jobs, invoices, inventory, staff and attendance, appointments,
            notes and documents. This can include personal data about your
            own customers and staff, and for clinics may include health
            information, which you are responsible for entering lawfully.
          </li>
          <li>
            <strong>Photos and camera:</strong> the app asks for camera access
            only to scan QR codes and barcodes, and for photo access only when
            you choose a picture for a customer profile. Images are not
            collected in the background.
          </li>
          <li>
            <strong>Notifications:</strong> if you allow them, a push
            notification token so we can send you alerts about your workspace.
          </li>
          <li>
            <strong>Technical data:</strong> device type, app version, IP
            address and basic logs used to keep the service secure and fix
            errors.
          </li>
        </ul>
        <p>We do not collect your precise location, contacts, or call/SMS logs.</p>
      </Section>

      <Section title="How we use it">
        <ul className="list-disc space-y-1 pl-5">
          <li>To provide, secure and support the BizTrack service.</li>
          <li>To send service messages such as sign-in, password reset and invoice emails.</li>
          <li>To process subscription payments, where a paid plan is used.</li>
          <li>To improve reliability and fix problems.</li>
        </ul>
        <p>
          Our lawful bases are performance of our contract with you, our
          legitimate interests in running a secure service, and legal
          obligations. We do not sell personal data and we do not use it for
          advertising.
        </p>
      </Section>

      <Section title="Who we share it with">
        <p>
          Only service providers that help us run BizTrack, such as hosting,
          email delivery, push notifications (Expo) and payment processing
          (Stripe). Optional features such as WhatsApp messaging are only
          used if your business turns them on. We may also disclose data where
          the law requires it.
        </p>
      </Section>

      <Section title="Security and retention">
        <p>
          Data is sent over encrypted connections (HTTPS) and each workspace&apos;s
          data is separated from other workspaces. We keep data for as long
          as the workspace is active. After an account is closed we delete or
          anonymise it within 90 days, except records we must keep by law
          (for example invoices and tax records).
        </p>
      </Section>

      <Section title="Your rights">
        <p>
          Under UK GDPR you can ask to see, correct, export or delete your
          personal data, object to or restrict its use, and complain to the
          Information Commissioner&apos;s Office (ico.org.uk). If your data is held
          in a business&apos;s workspace, please contact that business first; we
          will help them respond. Email us at{" "}
          <a className="text-indigo-600 underline" href={`mailto:${email}`}>
            {email}
          </a>
          .
        </p>
      </Section>

      <Section id="delete-account" title="Deleting your account and data">
        <p>
          To delete your BizTrack account and the personal data linked to it,
          email{" "}
          <a
            className="text-indigo-600 underline"
            href={`mailto:${email}?subject=Delete%20my%20BizTrack%20account`}
          >
            {email}
          </a>{" "}
          from the address you sign in with, with the subject &quot;Delete my
          BizTrack account&quot;. We verify the request and complete it within 30
          days. Workspace administrators can also ask us to delete an entire
          workspace and all of its data. Records we must keep by law are
          retained for the legally required period only.
        </p>
      </Section>

      <Section title="Children">
        <p>BizTrack is for businesses and is not directed at children under 16.</p>
      </Section>

      <Section title="Changes and contact">
        <p>
          We will post any changes on this page and update the date above.
          Questions? Contact {COMPANY_REGISTRATION.registeredCompany} at{" "}
          <a className="text-indigo-600 underline" href={`mailto:${email}`}>
            {email}
          </a>{" "}
          or by post at the registered office above.
        </p>
      </Section>
    </MarketingPageShell>
  );
}
