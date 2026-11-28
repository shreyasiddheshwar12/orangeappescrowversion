import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Download, Loader2 } from 'lucide-react';
import { Button } from '../components/ui/button';
import MediaKit from '../components/orange/MediaKit';
import { LogoMark } from '../components/orange/Logo';
import { instagramAPI, getErrorMessage } from '../lib/api';

/** Printable one-page media kit. "Download" uses the browser's Save as PDF. */
const MediaKitPage = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [kit, setKit] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    instagramAPI.mediaKit(id).then((r) => setKit(r.data)).catch((e) => setError(getErrorMessage(e, 'Media kit not found')));
  }, [id]);

  if (error) return <div className="flex min-h-screen items-center justify-center p-6 text-center">{error}</div>;
  if (!kit) return <div className="flex min-h-screen items-center justify-center"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>;

  const handle = kit.stats?.username;
  return (
    <div className="min-h-screen bg-background">
      <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-3 print:hidden">
        <Button variant="ghost" onClick={() => navigate(-1)}><ArrowLeft className="mr-2 h-4 w-4" />Back</Button>
        <Button onClick={() => window.print()} data-testid="download-media-kit"><Download className="mr-2 h-4 w-4" />Download PDF</Button>
      </div>
      <main className="mx-auto max-w-4xl space-y-6 px-4 pb-10 print:px-0">
        <header className="flex items-start justify-between border-b pb-4">
          <div>
            <p className="eyebrow">Media kit</p>
            <h1 className="font-display text-3xl">{kit.displayName}</h1>
            <p className="text-sm text-muted-foreground">{[handle && `@${handle}`, kit.niches?.length ? kit.niches.join(', ') : kit.niche, kit.location, kit.language].filter(Boolean).join(' · ')}</p>
            {kit.bio && <p className="mt-2 max-w-2xl text-sm">{kit.bio}</p>}
          </div>
          <LogoMark size={32} />
        </header>
        <MediaKit kit={kit} explainOpen />
        <p className="text-xs text-muted-foreground">Book this creator safely on Orange: payment is held until the content is live.</p>
      </main>
    </div>
  );
};

export default MediaKitPage;
