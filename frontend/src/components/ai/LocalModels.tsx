import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Download, Loader2, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';
import { useAIStore } from '@/stores/aiStore';

interface LocalModel {
  id: string;
  name: string;
  size: number;
  downloaded: boolean;
}

interface DownloadState {
  step: 'idle' | 'program' | 'model' | 'done' | 'failed' | 'cancelled';
  model: string | null;
  done: number;
  total: number;
  error: string | null;
}

interface Program {
  name: string;
  canCancel: boolean;
  canDelete: boolean;
}

const inGB = (bytes: number) => `${(bytes / 1e9).toFixed(1)} GB`;
const shortName = (name: string) => name.replace(/^.*\//, '').replace(/-GGUF(:.*)?$/i, '');
const reason = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong');

/** Pick a local AI model. The local AI program downloads it, and runs it when it is needed. */
export function LocalModels({ provider }: { provider: string }) {
  const { model: currentModel, loadModels, saveSettings } = useAIStore();
  const [supported, setSupported] = useState(true);
  const [program, setProgram] = useState<Program>({ name: '', canCancel: true, canDelete: true });
  const [memory, setMemory] = useState(0);
  const [models, setModels] = useState<LocalModel[] | null>(null);
  const [download, setDownload] = useState<DownloadState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const downloading = download?.step === 'program' || download?.step === 'model';

  const loadList = useCallback(async (): Promise<LocalModel[]> => {
    try {
      const response = await api.getLocalModels(provider);
      setSupported(response.supported);
      setProgram({ name: response.program, canCancel: response.can_cancel, canDelete: response.can_delete });
      setMemory(response.memory_gb);
      setModels(response.models);
      setError(null);
      return response.models;
    } catch (e) {
      setError(reason(e));
      return [];
    }
  }, [provider]);

  const choose = useCallback(async (id: string | null) => {
    await loadModels(provider, id);
    await saveSettings();
  }, [provider, loadModels, saveSettings]);

  useEffect(() => {
    void loadList();
    // A download goes on when this window is closed, so show it again
    api.getLocalDownload(provider).then((state) => {
      if (state.step === 'program' || state.step === 'model') setDownload(state);
    }).catch(() => undefined);
  }, [provider, loadList]);

  useEffect(() => {
    if (!downloading) return;
    const timer = setInterval(async () => {
      try {
        const state: DownloadState = await api.getLocalDownload(provider);
        setDownload(state);
        if (state.step === 'done') {
          const ready = (await loadList()).find((model) => model.name === state.model && model.downloaded);
          // Not if you just switched to another AI
          if (useAIStore.getState().provider === provider) await choose(ready ? ready.id : currentModel);
        }
      } catch {
        // The next try can work
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [provider, currentModel, downloading, loadList, choose]);

  const run = async (action: () => Promise<void>) => {
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(reason(e));
    }
  };

  const start = (name: string) => run(async () => setDownload(await api.startLocalDownload(provider, name)));
  const cancel = () => run(async () => { await api.cancelLocalDownload(provider); });
  const remove = (model: LocalModel) => run(async () => {
    await api.deleteLocalModel(provider, model.name);
    await loadList();
    await choose(model.id === currentModel ? null : currentModel);
  });

  if (!supported) return null;

  const problem = error || (download?.step === 'failed' ? download.error : null);
  const percent = download?.total ? Math.round((100 * download.done) / download.total) : 0;

  return (
    <section aria-label="Local models" className="space-y-3 border-t border-border/50 pt-4">
      <div>
        <h3 className="text-sm font-medium">Download a model to this computer</h3>
        <p className="text-xs text-muted-foreground">
          Free, and your resume stays here.{' '}
          {program.name === 'llama.cpp'
            ? 'The model comes from Hugging Face, and the llama.cpp program that runs it from GitHub.'
            : `${program.name || provider} gets the model from Hugging Face and runs it.`}{' '}
          Smaller models answer faster, bigger ones usually write better.
          {memory > 0 && ` These fit in this computer's memory (${memory} GB).`}
        </p>
      </div>

      {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}

      {downloading && download && (
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-3 text-sm">
            <span>
              {download.step === 'program' ? 'Getting llama.cpp ready' : `Downloading ${shortName(download.model || '')}`}
              {download.total > 0 && `: ${inGB(download.done)} of ${inGB(download.total)} (${percent}%)`}
            </span>
            {program.canCancel ? (
              <Button type="button" variant="outline" size="sm" onClick={cancel}>Cancel</Button>
            ) : (
              <span className="text-xs text-muted-foreground">To stop it, open {program.name}</span>
            )}
          </div>
          <div role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="h-2 rounded bg-secondary">
            <div className="h-2 rounded bg-primary transition-all" style={{ width: `${percent}%` }} />
          </div>
        </div>
      )}

      {!models && !problem && (
        <p className="flex items-center text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 mr-2 animate-spin" />
          Loading the list of models...
        </p>
      )}
      {!models && problem && <Button type="button" variant="outline" size="sm" onClick={loadList}>Try again</Button>}

      <ul className="max-h-64 overflow-y-auto divide-y divide-border/50">
        {models?.map((model) => (
          <li key={model.id} className="flex items-center justify-between gap-3 py-2 pr-2 text-sm">
            <span className="min-w-0 truncate">
              {shortName(model.name)} <span className="text-muted-foreground">{inGB(model.size)}</span>
            </span>
            {model.downloaded ? (
              <span className="flex items-center gap-2">
                {model.id === currentModel ? (
                  <span className="flex items-center text-green-500"><CheckCircle2 className="h-4 w-4 mr-1" />In use</span>
                ) : (
                  <Button type="button" variant="secondary" size="sm" onClick={() => run(() => choose(model.id))}>Use</Button>
                )}
                {program.canDelete && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    aria-label={`Delete ${shortName(model.name)}`}
                    title="Delete from this computer"
                    disabled={downloading}
                    onClick={() => remove(model)}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                )}
              </span>
            ) : (
              <Button type="button" variant="outline" size="sm" disabled={downloading} onClick={() => start(model.name)}>
                <Download className="h-4 w-4 mr-2" />
                Download
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
