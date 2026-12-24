import {useEffect, useRef, useState} from 'react';
import {X} from 'lucide-react';

const SUCCESS_MS = 4500;

/**
 * Edge toast. Errors stay until dismissed; success notices dismiss after 4.5 s,
 * pausing while hovered or focused. The live regions stay mounted so updates
 * are announced and the exit transition can play.
 */
export function Toast({error, notice, dismiss}: {error: string; notice: string; dismiss(): void}) {
  const text = error || notice;
  const [shown, setShown] = useState({text, error: Boolean(error)});
  const remaining = useRef(SUCCESS_MS);
  const started = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const stop = () => {window.clearTimeout(timer.current); timer.current = undefined;};
  const start = () => {stop(); started.current = Date.now(); timer.current = window.setTimeout(dismiss, remaining.current);};
  useEffect(() => {if (text) setShown({text, error: Boolean(error)});}, [text, error]);
  useEffect(() => {
    remaining.current = SUCCESS_MS;
    if (notice && !error) start(); else stop();
    return stop;
  }, [notice, error]);
  const pause = () => {if (timer.current === undefined) return; stop(); remaining.current = Math.max(800, remaining.current - (Date.now() - started.current));};
  const resume = () => {if (notice && !error && timer.current === undefined) start();};
  const open = Boolean(text);
  return <div className={`toast ${shown.error ? 'error' : ''}`} data-open={open} inert={!open} onMouseEnter={pause} onMouseLeave={resume} onFocus={pause} onBlur={resume}>
    <div role="alert" className="toast-text">{shown.error ? shown.text : ''}</div>
    <div role="status" aria-live="polite" className="toast-text">{!shown.error ? shown.text : ''}</div>
    <button className="icon ghost" aria-label="关闭提示" onClick={dismiss}><X size={16}/></button>
  </div>;
}
