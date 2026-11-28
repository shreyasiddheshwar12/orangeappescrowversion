import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Instagram, Loader2, RefreshCw, FileText } from 'lucide-react';
import { Button } from '../ui/button';
import { instagramAPI, getErrorMessage } from '../../lib/api';
import { toast } from 'sonner';

const count = (n) => (n == null ? '—' : n >= 1000000 ? `${(n / 1000000).toFixed(1)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}K` : String(n));

/** Creator dashboard: connect Instagram, see the numbers brands see, refresh them. */
const InstagramCard = ({ profileId }) => {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState('');

  useEffect(() => { instagramAPI.myStats().then((r) => setData(r.data)).catch(() => setData({ connected: false })); }, []);

  const connect = async () => {
    setBusy('connect');
    try {
      const { data: res } = await instagramAPI.connect();
      sessionStorage.setItem('orange_ig_return', '/dashboard/creator');
      window.location.href = res.authorizationUrl;
    } catch (e) {
      toast.error(getErrorMessage(e, "Couldn't start the Instagram connection"));
      setBusy('');
    }
  };

  const refresh = async () => {
    setBusy('refresh');
    try {
      const { data: res } = await instagramAPI.refresh();
      setData(res);
      toast.success(res.note || 'Instagram numbers updated');
    } catch (e) {
      toast.error(getErrorMessage(e, "Couldn't update from Instagram"));
    } finally {
      setBusy('');
    }
  };

  if (!data) return <div className="surface flex h-28 items-center justify-center p-5"><Loader2 className="h-5 w-5 animate-spin text-primary" /></div>;
  const s = data.stats;

  return (
    <div className="surface p-5" data-testid="instagram-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow flex items-center gap-1"><Instagram className="h-3.5 w-3.5" />Instagram</p>
          <p className="mt-2 font-display text-xl">{data.connected ? (s?.username ? `@${s.username}` : 'Connected') : 'Not connected'}</p>
          <p className="mt-1 text-sm text-muted-foreground">
            {data.connected ? 'Brands see these numbers in your media kit.' : 'Connect a Business or Creator account so brands can see your real reach and engagement.'}
          </p>
        </div>
        <div className="flex gap-2">
          {data.connected ? (
            <>
              <Button variant="outline" size="sm" onClick={refresh} disabled={!!busy} data-testid="instagram-refresh">{busy === 'refresh' ? <Loader2 className="animate-spin" /> : <RefreshCw />}Refresh</Button>
              {profileId && <Button variant="outline" size="sm" onClick={() => navigate(`/media-kit/${profileId}`)}><FileText />Media kit</Button>}
            </>
          ) : (
            <Button size="sm" onClick={connect} disabled={!!busy} data-testid="instagram-connect">{busy === 'connect' ? <Loader2 className="animate-spin" /> : <Instagram />}Connect Instagram</Button>
          )}
        </div>
      </div>
      {data.connected && s && (
        <div className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
          <div><p className="text-xs text-muted-foreground">Followers</p><p className="num font-semibold">{count(s.followers)}</p></div>
          <div><p className="text-xs text-muted-foreground">Engagement</p><p className="num font-semibold">{s.engagementRate != null ? `${s.engagementRate}%` : '—'}</p></div>
          <div><p className="text-xs text-muted-foreground">Avg reel views</p><p className="num font-semibold">{count(s.avgReelViews)}</p></div>
          <div><p className="text-xs text-muted-foreground">28-day reach</p><p className="num font-semibold">{count(s.reach28d)}</p></div>
        </div>
      )}
      {data.connected && !s && <p className="mt-3 text-sm text-muted-foreground">Pulling your numbers from Instagram. Press Refresh in a minute.</p>}
      {s?.missing?.length > 0 && <p className="mt-3 text-xs text-muted-foreground">Not available yet: {s.missing.join(' ')}</p>}
    </div>
  );
};

export default InstagramCard;
