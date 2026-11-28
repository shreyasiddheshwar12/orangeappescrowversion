import { Link, useLocation } from 'react-router-dom';
import Logo from '../components/orange/Logo';

// Business details come from the hosting settings so they are never hard-coded.
const COMPANY = process.env.REACT_APP_COMPANY_NAME || 'Orange';
const EMAIL = process.env.REACT_APP_CONTACT_EMAIL || '';
const ADDRESS = process.env.REACT_APP_COMPANY_ADDRESS || '';
const UPDATED = '28 November 2026';

const Mail = () => (EMAIL
  ? <a className="text-orange-700 underline" href={`mailto:${EMAIL}`}>{EMAIL}</a>
  : <>us through the <Link className="text-orange-700 underline" to="/contact">contact page</Link></>);

const PAGES = {
  terms: {
    title: 'Terms of use',
    body: (
      <>
        <p>These terms apply when you use {COMPANY} ("Orange") as a business or as a creator. By creating an account you agree to them.</p>
        <h2>What Orange does</h2>
        <p>Orange helps local businesses find creators, agree on a collaboration, and pay for it. Orange is a marketplace. The business and the creator are responsible for the content they agree on and publish.</p>
        <h2>Accounts</h2>
        <p>You must give accurate details and keep your password private. One person or business per account. We may suspend accounts that break these terms, try to move payments off Orange, or misuse other people's content.</p>
        <h2>Payments</h2>
        <p>Businesses pay through our payment partner, Razorpay. The payment is held until the business approves the content, then released to the creator minus Orange's commission, which is shown before you agree. Orange does not offer a legal escrow service.</p>
        <h2>Content</h2>
        <p>Creators keep ownership of their content. By completing a collaboration the creator lets the business share and promote that content on its own channels, unless both sides agree otherwise in writing on Orange.</p>
        <h2>Disputes</h2>
        <p>If something goes wrong, either side can raise a dispute from the collaboration. Orange reviews it and decides whether the payment is released or refunded. See the <Link className="text-orange-700 underline" to="/refunds">refund policy</Link>.</p>
        <h2>Liability</h2>
        <p>Orange is provided as is. To the extent the law allows, Orange is not liable for indirect losses, and our total liability for any collaboration is limited to the fees Orange earned on it.</p>
        <h2>Changes</h2>
        <p>We may update these terms and will show the new date here. These terms are governed by the laws of India.</p>
      </>
    ),
  },
  privacy: {
    title: 'Privacy policy',
    body: (
      <>
        <p>This explains what {COMPANY} collects and why.</p>
        <h2>What we collect</h2>
        <ul>
          <li>Account details: email, password (stored only as a secure hash), and your role.</li>
          <li>Profile details you add: names, location, niches, rates, and photos or videos you upload.</li>
          <li>Instagram details if you connect it: username, follower count and engagement figures.</li>
          <li>Collaboration records: requests, messages, content links, ratings and payment status.</li>
          <li>Visits to offer links: we store a one-way code made from your device details, not your IP address, to count unique visits.</li>
        </ul>
        <h2>How we use it</h2>
        <p>To run the marketplace, match businesses with creators, process payments through Razorpay, prevent fraud, and show businesses how their campaigns performed. If the Growth Assistant is used, a business's goal and profile may be processed by our AI provider to draft a plan.</p>
        <h2>Who we share it with</h2>
        <p>Only the services we need to run Orange: hosting, database, Razorpay for payments, Instagram when you connect it, and our AI provider. We do not sell your data.</p>
        <h2>Your choices</h2>
        <p>You can edit your profile at any time. To delete your account and data, contact <Mail />.</p>
      </>
    ),
  },
  refunds: {
    title: 'Refunds and cancellations',
    body: (
      <>
        <h2>Before the creator accepts</h2>
        <p>You are not charged until a creator accepts and you choose to pay.</p>
        <h2>After you pay</h2>
        <p>Your payment is held until you approve the content. If the creator cancels or does not deliver, or a dispute is decided in your favour, the held amount is refunded to your original payment method. Razorpay refunds usually reach you within 5 to 7 working days.</p>
        <h2>After you approve</h2>
        <p>Once you approve the content and the payment is released to the creator, it cannot be refunded.</p>
        <h2>How to ask</h2>
        <p>Raise a dispute from the collaboration, or contact <Mail />.</p>
      </>
    ),
  },
  contact: {
    title: 'Contact us',
    body: (
      <>
        <p>Questions, support or account deletion requests:</p>
        {EMAIL && <p>Email: <Mail /></p>}
        {ADDRESS && <p>Address: {ADDRESS}</p>}
        <p>We reply within 2 working days.</p>
      </>
    ),
  },
};

const Legal = () => {
  const key = useLocation().pathname.replace('/', '');
  const page = PAGES[key] || PAGES.terms;
  return (
    <div className="min-h-screen bg-background text-ink">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-4 py-5 sm:px-6">
        <Link to="/"><Logo /></Link>
      </header>
      <main className="mx-auto max-w-3xl px-4 pb-20 pt-6 sm:px-6">
        <h1 className="display text-4xl">{page.title}</h1>
        <p className="mt-2 text-sm text-ink-500">Last updated {UPDATED}</p>
        <div className="legal mt-8 space-y-4 text-[15px] leading-relaxed text-ink-700 [&_h2]:mt-8 [&_h2]:font-semibold [&_h2]:text-ink [&_ul]:list-disc [&_ul]:space-y-1 [&_ul]:pl-5">
          {page.body}
        </div>
        <nav className="mt-12 flex flex-wrap gap-5 border-t border-border pt-6 text-sm text-ink-500">
          <Link to="/terms" className="hover:text-ink">Terms</Link>
          <Link to="/privacy" className="hover:text-ink">Privacy</Link>
          <Link to="/refunds" className="hover:text-ink">Refunds</Link>
          <Link to="/contact" className="hover:text-ink">Contact</Link>
        </nav>
      </main>
    </div>
  );
};

export default Legal;
