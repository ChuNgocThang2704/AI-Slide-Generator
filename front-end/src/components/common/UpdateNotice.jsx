import React from 'react';
import { RefreshCw, X } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';
import './UpdateNotice.css';

const CHECK_EVERY_MS = 3 * 60 * 1000;
const BUNDLE_RE = /\/assets\/index-[\w-]+\.js/;

// The bundle this tab is running, read from its own script tag; absent in the dev server.
const runningBundle = () => {
  const script = [...document.querySelectorAll('script[type="module"][src]')].find((node) => BUNDLE_RE.test(node.src));
  return script ? script.src.match(BUNDLE_RE)[0] : null;
};

// A tab left open across a deploy keeps running the old code until it is reloaded. This asks the
// server for the current page now and then (and when the tab comes back into focus) and, when its
// bundle differs, offers a reload instead of leaving the user on an outdated screen.
export default function UpdateNotice() {
  const { tr } = useI18n();
  const [outdated, setOutdated] = React.useState(false);
  const [dismissed, setDismissed] = React.useState(false);

  React.useEffect(() => {
    const current = runningBundle();
    if (!current) return undefined;
    let stopped = false;
    const check = async () => {
      if (document.visibilityState === 'hidden') return;
      try {
        const response = await fetch('/index.html', { cache: 'no-store' });
        if (!response.ok) return;
        const latest = (await response.text()).match(BUNDLE_RE)?.[0];
        if (!stopped && latest && latest !== current) setOutdated(true);
      } catch {
        // offline or the server is restarting: try again on the next round
      }
    };
    const timer = window.setInterval(check, CHECK_EVERY_MS);
    window.addEventListener('focus', check);
    document.addEventListener('visibilitychange', check);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      window.removeEventListener('focus', check);
      document.removeEventListener('visibilitychange', check);
    };
  }, []);

  if (!outdated || dismissed) return null;
  return (
    <div className="update-notice" role="status">
      <RefreshCw size={16} />
      <span>{tr('Đã có phiên bản mới của LecGen. Tải lại trang để dùng bản mới nhất.')}</span>
      <button type="button" className="update-notice-reload" onClick={() => window.location.reload()}>{tr('Tải lại')}</button>
      <button type="button" className="update-notice-close" onClick={() => setDismissed(true)} aria-label={tr('Đóng')}><X size={15} /></button>
    </div>
  );
}
