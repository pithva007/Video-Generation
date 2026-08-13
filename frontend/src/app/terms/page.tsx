"use client";

import React from "react";
import { PageWrapper } from "../../components/layout/PageWrapper";
import Link from "next/link";

export default function TermsPage() {
  return (
    <PageWrapper requireAuth={false}>
      <div className="max-w-4xl mx-auto space-y-10 py-6">
        {/* Header section */}
        <div className="border-b border-border pb-8">
          <span className="eyebrow block mb-3">Legal Agreement</span>
          <h1 className="h-display text-[clamp(36px,6vw,56px)] leading-tight">
            Terms &amp; Conditions
          </h1>
          <p className="mt-3 text-sm font-mono text-text-secondary">
            Last Updated: August 13, 2026
          </p>
          <p className="mt-4 text-[15px] leading-relaxed text-text-secondary max-w-[70ch]">
            These Terms &amp; Conditions (&quot;Terms&quot;) govern your access to and use of{" "}
            <strong className="text-text-primary">SHOAI</strong>, an AI-powered video production platform operated by{" "}
            <strong className="text-text-primary">QuantumAI OS Private Limited</strong> (&quot;SHOAI&quot;, &quot;we&quot;, &quot;us&quot;, or &quot;our&quot;).
          </p>
          <div className="mt-6 p-4 rounded-card bg-surface border border-border text-sm text-text-primary leading-relaxed">
            By creating an account, accessing the platform, purchasing a subscription, credits, or any other paid service, you agree to these Terms. If you do not agree, please do not use SHOAI.
          </div>
        </div>

        {/* Content Body */}
        <div className="space-y-10 text-[15px] leading-relaxed text-text-primary">
          {/* Section 1 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              1. About SHOAI
            </h2>
            <p>
              SHOAI is a software platform that helps users create short-form videos from titles, scripts, prompts, and other user-provided materials.
            </p>
            <p>
              Depending on the selected format and mode, SHOAI may use automated research, licensed stock footage, AI-generated visuals, AI-generated voiceovers, music, subtitles, and automated video rendering.
            </p>
            <p>
              SHOAI is intended to assist with video production and does not guarantee that every generated video will meet a user&apos;s specific creative, factual, commercial, or technical expectations.
            </p>
          </section>

          {/* Section 2 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              2. Account Registration
            </h2>
            <p>You must provide accurate information when creating an account.</p>
            <p>
              You are responsible for maintaining the confidentiality of your login credentials and for all activity conducted through your account.
            </p>
            <p>
              You must notify us promptly if you believe your account has been accessed without authorization.
            </p>
            <p>
              You must be at least 18 years old, or have the necessary authorization from a parent, guardian, or organization to use the service.
            </p>
          </section>

          {/* Section 3 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              3. User Content
            </h2>
            <p>
              You may provide scripts, text, images, logos, trademarks, audio, video, prompts, or other materials (&quot;User Content&quot;) to create videos.
            </p>
            <p>
              You are solely responsible for ensuring that you have all necessary rights, permissions, licenses, and consents to use User Content through SHOAI.
            </p>
            <p>You must not upload or provide content that:</p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>infringes copyright, trademark, privacy, publicity, or other rights;</li>
              <li>is unlawful, fraudulent, deceptive, or misleading;</li>
              <li>impersonates another person without appropriate authorization;</li>
              <li>contains malicious code or attempts to compromise the platform;</li>
              <li>violates applicable laws or regulations; or</li>
              <li>violates the terms or policies of third-party platforms or services.</li>
            </ul>
          </section>

          {/* Section 4 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              4. AI-Generated Content
            </h2>
            <p>
              SHOAI uses artificial intelligence and automated systems to generate and assemble video content.
            </p>
            <p>
              AI-generated content may contain inaccuracies, inconsistencies, unexpected visual or audio results, factual errors, or other imperfections.
            </p>
            <p>
              You are responsible for reviewing your generated video before publishing, distributing, advertising, or otherwise using it.
            </p>
            <p>
              SHOAI does not guarantee that AI-generated content will be unique, error-free, suitable for a particular purpose, or free from similarity to content generated for other users.
            </p>
          </section>

          {/* Section 5 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              5. Research and Information
            </h2>
            <p>
              Certain SHOAI workflows may use automated web research or third-party information sources to assist with scene planning and content creation.
            </p>
            <p>
              Information obtained through automated research may be incomplete, outdated, inaccurate, or incorrectly interpreted.
            </p>
            <p>
              SHOAI does not guarantee the accuracy or completeness of research-derived information. You are responsible for independently verifying material facts before using generated content for commercial, educational, legal, financial, medical, or other consequential purposes.
            </p>
          </section>

          {/* Section 6 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              6. Stock Footage and Third-Party Assets
            </h2>
            <p>
              SHOAI may use footage, images, music, fonts, voice technology, AI models, APIs, and other assets provided by third parties.
            </p>
            <p>
              Stock footage and other third-party assets are subject to the applicable licenses and terms of the respective providers.
            </p>
            <p>
              Where SHOAI provides licensed stock footage, the applicable third-party license governs the permitted use of that particular asset.
            </p>
            <p>
              You must not represent third-party assets as being exclusively owned by you where the applicable license does not permit such use.
            </p>
          </section>

          {/* Section 7 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              7. Ownership of User Content and Output
            </h2>
            <p>
              You retain your rights in the original User Content that you submit to SHOAI.
            </p>
            <p>
              Subject to these Terms, payment of applicable fees, and any third-party rights or licenses applicable to individual assets, you may use videos generated through your account for your permitted personal or commercial purposes.
            </p>
            <p>
              Certain elements incorporated into a generated video may be subject to third-party licenses, and those rights do not transfer to you merely because they appear in your generated video.
            </p>
            <p>SHOAI does not claim ownership of your original User Content.</p>
            <p>
              You grant SHOAI a limited license to process, reproduce, transmit, store, and otherwise use your User Content only as reasonably necessary to provide, maintain, secure, and improve the service, subject to our Privacy Policy and applicable law.
            </p>
          </section>

          {/* Section 8 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              8. Commercial Use
            </h2>
            <p>Paid users may use eligible generated outputs for commercial purposes, subject to:</p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>these Terms;</li>
              <li>the applicable subscription or usage plan;</li>
              <li>third-party asset licenses;</li>
              <li>applicable laws; and</li>
              <li>the policies of platforms on which the content is published.</li>
            </ul>
            <p>
              You are responsible for obtaining any additional permissions required for commercial use of people, brands, trademarks, products, locations, music, or other third-party material included in your content.
            </p>
          </section>

          {/* Section 9 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              9. Payments, Subscriptions and Credits
            </h2>
            <p>Certain SHOAI features require payment.</p>
            <p>
              Prices, subscription terms, usage limits, credits, and included features are displayed at the time of purchase.
            </p>
            <p>
              Subscriptions may automatically renew unless cancelled before the applicable renewal date.
            </p>
            <p>
              Credits or usage allowances may have expiration dates, restrictions, or other conditions specified at the time of purchase.
            </p>
            <p>
              You authorize SHOAI and its payment service providers to charge the applicable payment method for purchases and recurring subscriptions that you have authorized.
            </p>
            <p>
              We may change pricing for future purchases or renewal periods by providing reasonable notice where required by applicable law.
            </p>
          </section>

          {/* Section 10 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              10. Refunds and Cancellations
            </h2>
            <p>
              Because SHOAI is a digital service that may consume AI-generation, media, rendering, and other third-party resources when a job is initiated, payments for completed generations or consumed credits are generally non-refundable.
            </p>
            <p>Refunds may be considered on a case-by-case basis for:</p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>duplicate charges;</li>
              <li>unauthorized charges;</li>
              <li>technical failures where the purchased service was not delivered; or</li>
              <li>other circumstances where a refund is required by applicable law.</li>
            </ul>
            <p>
              Subscription cancellations generally stop future renewals and do not automatically refund amounts already paid for the current billing period.
            </p>
            <p>
              To request a refund or billing review, contact us at{" "}
              <a href="mailto:ssup@sholabs.ai" className="text-accent underline font-medium hover:brightness-110">
                ssup@sholabs.ai
              </a>.
            </p>
          </section>

          {/* Section 11 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              11. Service Availability
            </h2>
            <p>
              We aim to keep SHOAI available and reliable but do not guarantee uninterrupted or error-free operation.
            </p>
            <p>
              The service may be temporarily unavailable due to maintenance, upgrades, infrastructure issues, third-party service interruptions, security incidents, or circumstances beyond our reasonable control.
            </p>
            <p>
              AI generation times may vary depending on demand, provider availability, job complexity, and other technical factors.
            </p>
          </section>

          {/* Section 12 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              12. Third-Party Services
            </h2>
            <p>
              SHOAI may rely on third-party providers for AI models, cloud infrastructure, payment processing, stock media, web research, voice generation, storage, analytics, and other services.
            </p>
            <p>
              Third-party services may change, become unavailable, impose limitations, or modify their pricing or policies.
            </p>
            <p>
              SHOAI is not responsible for failures caused solely by third-party services beyond our reasonable control.
            </p>
          </section>

          {/* Section 13 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              13. Prohibited Use
            </h2>
            <p>You may not use SHOAI to:</p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>violate applicable law;</li>
              <li>infringe intellectual property or other rights;</li>
              <li>create fraudulent or deceptive content;</li>
              <li>facilitate scams, impersonation, or identity theft;</li>
              <li>distribute malware or malicious code;</li>
              <li>attempt to bypass usage limits, authentication, or security controls;</li>
              <li>reverse engineer or interfere with the platform;</li>
              <li>resell access to SHOAI without authorization; or</li>
              <li>use the platform in a manner that could reasonably harm SHOAI, its users, or third-party providers.</li>
            </ul>
            <p>We may suspend or terminate accounts that violate these Terms.</p>
          </section>

          {/* Section 14 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              14. Intellectual Property
            </h2>
            <p>
              The SHOAI platform, including its software, interface, branding, trademarks, logos, workflows, designs, and underlying technology, is owned by or licensed to QuantumAI OS Private Limited and is protected by applicable intellectual property laws.
            </p>
            <p>
              Except for the rights expressly granted under these Terms, no rights in the SHOAI platform are transferred to you.
            </p>
            <p>
              <strong>SHOAI</strong> and associated branding may be trademarks or trade names of QuantumAI OS Private Limited or its affiliates.
            </p>
          </section>

          {/* Section 15 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              15. Privacy
            </h2>
            <p>
              Our collection and use of personal information is described in our <strong>Privacy Policy</strong>.
            </p>
            <p>
              By using SHOAI, you acknowledge that certain information must be processed to provide authentication, account management, payments, video generation, storage, customer support, security, and other platform functions.
            </p>
          </section>

          {/* Section 16 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              16. Account Suspension and Termination
            </h2>
            <p>We may suspend or terminate your account if:</p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>you materially breach these Terms;</li>
              <li>your use creates a security or legal risk;</li>
              <li>you engage in fraudulent or abusive activity;</li>
              <li>you fail to pay applicable fees; or</li>
              <li>we are required to do so by law.</li>
            </ul>
            <p>You may stop using the service and cancel your subscription at any time.</p>
            <p>Termination does not affect rights or obligations that accrued before termination.</p>
          </section>

          {/* Section 17 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              17. Disclaimer
            </h2>
            <p>
              SHOAI is provided on an &quot;as available&quot; and &quot;as is&quot; basis to the maximum extent permitted by applicable law.
            </p>
            <p>We do not guarantee that the platform or generated outputs will be:</p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>uninterrupted;</li>
              <li>completely accurate;</li>
              <li>error-free;</li>
              <li>suitable for every purpose;</li>
              <li>compatible with every platform; or</li>
              <li>free from third-party claims.</li>
            </ul>
            <p>You are responsible for reviewing generated content before publication or commercial use.</p>
          </section>

          {/* Section 18 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              18. Limitation of Liability
            </h2>
            <p>
              To the maximum extent permitted by applicable law, QuantumAI OS Private Limited and its directors, employees, affiliates, and service providers will not be liable for indirect, incidental, special, consequential, or punitive damages, or for loss of profits, revenue, data, business opportunities, or goodwill arising from your use of SHOAI.
            </p>
            <p>
              To the maximum extent permitted by applicable law, our aggregate liability arising from your use of SHOAI will be limited to the amount you paid to SHOAI for the service giving rise to the claim during the applicable period preceding the event giving rise to the claim.
            </p>
            <p>Nothing in these Terms excludes or limits liability that cannot legally be excluded or limited.</p>
          </section>

          {/* Section 19 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              19. Indemnification
            </h2>
            <p>
              You agree to indemnify and hold harmless QuantumAI OS Private Limited and its directors, employees, affiliates, and service providers from claims, losses, damages, liabilities, and expenses arising from:
            </p>
            <ul className="list-disc list-inside space-y-1.5 pl-2 text-text-secondary">
              <li>your User Content;</li>
              <li>your violation of these Terms;</li>
              <li>your violation of applicable law; or</li>
              <li>your infringement of third-party rights.</li>
            </ul>
          </section>

          {/* Section 20 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              20. Changes to These Terms
            </h2>
            <p>We may update these Terms from time to time.</p>
            <p>
              When material changes are made, we may provide notice through the platform, email, or other reasonable means.
            </p>
            <p>
              Your continued use of SHOAI after the updated Terms become effective constitutes acceptance of the revised Terms.
            </p>
          </section>

          {/* Section 21 */}
          <section className="space-y-3">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              21. Governing Law
            </h2>
            <p>
              These Terms shall be governed by and interpreted in accordance with the laws of <strong>India</strong>.
            </p>
            <p>
              Subject to applicable law, courts having jurisdiction over the registered office of QuantumAI OS Private Limited shall have jurisdiction over disputes arising from these Terms.
            </p>
          </section>

          {/* Section 22 */}
          <section className="space-y-4">
            <h2 className="font-display text-2xl font-bold tracking-tight text-text-primary border-b border-border/50 pb-2">
              22. Contact
            </h2>
            <p>For questions regarding these Terms, billing, refunds, or the SHOAI platform, contact:</p>
            <div className="p-4 rounded-card bg-surface border border-border space-y-1">
              <p className="font-bold text-text-primary">QuantumAI OS Private Limited</p>
              <p className="text-text-secondary">
                Email:{" "}
                <a href="mailto:ssup@sholabs.ai" className="text-accent underline font-medium hover:brightness-110">
                  ssup@sholabs.ai
                </a>
              </p>
            </div>
          </section>
        </div>

        {/* Footer info */}
        <div className="border-t border-border pt-8 text-center text-xs font-mono text-text-secondary space-y-1">
          <p className="font-medium text-text-primary">SHOAI by QuantumAI OS Pvt. Ltd.</p>
          <p>© 2026 QuantumAI OS Private Limited. All rights reserved.</p>
          <div className="pt-4">
            <Link href="/studio" className="text-accent hover:underline">
              ← Return to Studio
            </Link>
          </div>
        </div>
      </div>
    </PageWrapper>
  );
}
