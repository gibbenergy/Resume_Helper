/**
 * Test Suite: AI Store
 *
 * The chosen AI provider is remembered, and failures are shown as failures.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { api } from '@/lib/api';
import { useAIStore } from '@/stores/aiStore';

vi.mock('@/lib/api', () => ({
  api: {
    getAISettings: vi.fn(),
    saveAISettings: vi.fn(),
    getModels: vi.fn(),
    getCost: vi.fn(),
    testApiKey: vi.fn(),
    analyzeJob: vi.fn(),
    tailorResume: vi.fn(),
    generateCoverLetter: vi.fn(),
    getImprovementSuggestions: vi.fn(),
    updateLiteLLM: vi.fn(),
  },
}));

const server = vi.mocked(api);
const store = () => useAIStore.getState();
const startState = useAIStore.getState();
const models = (...names: string[]) => ({ success: true, models: names, default: names[0] ?? null });

beforeEach(() => {
  vi.resetAllMocks();
  useAIStore.setState(startState, true);
  server.getCost.mockResolvedValue({ success: true, cost: 0, display: '$0.000000' });
  server.saveAISettings.mockResolvedValue({ success: true, has_key: true });
});

describe('AI Store: remembered provider', () => {
  it('starts with the saved provider and model, without testing the key', async () => {
    server.getAISettings.mockResolvedValue({ provider: 'OpenAI', model: 'openai/b', has_key: true });
    server.getModels.mockResolvedValue(models('openai/a', 'openai/b'));
    await store().loadSettings();
    expect(store()).toMatchObject({ provider: 'OpenAI', model: 'openai/b', hasSavedKey: true });
    expect(server.testApiKey).not.toHaveBeenCalled();
    expect(server.saveAISettings).not.toHaveBeenCalled();
  });

  it('uses the suggested model when the saved one is gone', async () => {
    server.getAISettings.mockResolvedValue({ provider: 'OpenAI', model: 'openai/retired', has_key: true });
    server.getModels.mockResolvedValue(models('openai/a', 'openai/b'));
    await store().loadSettings();
    expect(store().model).toBe('openai/a');
  });

  it('keeps the saved local model while the local server is off', async () => {
    server.getAISettings.mockResolvedValue({ provider: 'LM Studio', model: 'openai/mine', has_key: true });
    server.getModels.mockResolvedValue(models());
    await store().loadSettings();
    expect(store()).toMatchObject({ model: 'openai/mine', availableModels: ['openai/mine'] });
  });

  it('saves a new choice and clears the typed key of the previous provider', async () => {
    useAIStore.setState({ provider: 'OpenAI', apiKey: 'sk-typed', hasSavedKey: true });
    server.getModels.mockResolvedValue(models('groq/a'));
    server.saveAISettings.mockResolvedValue({ success: true, has_key: false });
    await store().setProvider('Groq (High-Speed)');
    expect(server.saveAISettings).toHaveBeenCalledWith('Groq (High-Speed)', 'groq/a');
    expect(store()).toMatchObject({ apiKey: '', hasSavedKey: false, model: 'groq/a' });

    await store().setModel('groq/b');
    expect(server.saveAISettings).toHaveBeenLastCalledWith('Groq (High-Speed)', 'groq/b');
  });

  it('ignores a slow model list of a provider that is no longer chosen', async () => {
    let finishSlow = (_: unknown) => {};
    server.getModels.mockImplementation((provider: string) =>
      provider === 'OpenAI' ? new Promise((resolve) => (finishSlow = resolve)) : Promise.resolve(models('groq/a')));
    const slow = store().setProvider('OpenAI');
    await store().setProvider('Groq (High-Speed)');
    finishSlow(models('openai/a'));
    await slow;
    expect(store()).toMatchObject({ provider: 'Groq (High-Speed)', model: 'groq/a' });
    expect(server.saveAISettings).toHaveBeenCalledTimes(1);
  });

  it('is ready with a saved key, and always for local providers', () => {
    const status = () => { store().updateAIStatus(); return store().aiStatus; };
    useAIStore.setState({ provider: 'OpenAI', apiKey: 'sk-typed-only', hasSavedKey: false });
    expect(status()).toContain('Setup needed');
    useAIStore.setState({ hasSavedKey: true });
    expect(status()).toContain('Ready');
    useAIStore.setState({ provider: 'LM Studio', hasSavedKey: false });
    expect(status()).toContain('Ready');
  });
});

describe('AI Store: key test', () => {
  it('shows the reason and keeps the typed key when it fails', async () => {
    useAIStore.setState({ provider: 'OpenAI', apiKey: 'sk-wrong' });
    server.testApiKey.mockResolvedValue({ success: false, message: 'Incorrect API key' });
    expect(await store().testApiKey()).toBe(false);
    expect(store()).toMatchObject({ error: 'Incorrect API key', hasSavedKey: false, apiKey: 'sk-wrong', testingApiKey: false });
  });

  it('updates the session cost, because the test is a small AI request', async () => {
    server.testApiKey.mockResolvedValue({ success: true });
    server.getCost.mockResolvedValue({ success: true, cost: 0.01, display: '$0.010000 + 1 answer with unknown price' });
    await store().testApiKey();
    await vi.waitFor(() => expect(store().costDisplay).toBe('$0.010000 + 1 answer with unknown price'));
  });

  it('clears the typed key after it was saved', async () => {
    useAIStore.setState({ provider: 'OpenAI', apiKey: 'sk-good' });
    server.testApiKey.mockResolvedValue({ success: true });
    expect(await store().testApiKey()).toBe(true);
    expect(store()).toMatchObject({ error: null, hasSavedKey: true, apiKey: '' });
  });
});

describe('AI Store: failures', () => {
  const resume = { personal_info: { full_name: 'Sample' } } as any;
  const failed = { success: false, error: 'Sample outage' };
  const analysis = { success: true, analysis: { match_score: 80 } } as any;

  const tasks = [
    ['tailorResume', 'tailorResume', 'tailoredResume', { success: true, tailored_resume: { summary: 'Good' } }],
    ['generateCoverLetter', 'generateCoverLetter', 'coverLetter', { success: true, body_content: 'Good' }],
    ['getImprovementSuggestions', 'getImprovementSuggestions', 'improvementSuggestions', { success: true, content: '- Good' }],
  ] as const;

  it.each(tasks)('%s shows the reason and keeps the earlier result', async (action, call, result, good) => {
    useAIStore.setState({ jobAnalysis: analysis });
    server[call].mockResolvedValueOnce(good);
    await store()[action](resume, 'Job');
    expect(store()[result]).toEqual(good);
    expect(store().error).toBeNull();
    expect(store().processingStatus).toContain('successfully');
    const edited = store().editedContent;

    server[call].mockResolvedValueOnce(failed);
    await store()[action](resume, 'Job');
    expect(store()[result]).toEqual(good);
    expect(store().editedContent).toEqual(edited);
    expect(store().error).toBe('Sample outage');
    expect(store().processingStatus).not.toContain('successfully');
    expect(store()).toMatchObject({ tailoring: false, generatingCoverLetter: false, gettingSuggestions: false });
  });

  it('does not tailor when the automatic analysis failed', async () => {
    server.analyzeJob.mockResolvedValue(failed);
    await store().tailorResume(resume, 'Job');
    expect(server.tailorResume).not.toHaveBeenCalled();
    expect(store()).toMatchObject({ error: 'Sample outage', tailoring: false, tailoredResume: null });
  });

  it('does not keep a failed or outdated analysis', async () => {
    useAIStore.setState({ jobAnalysis: analysis });
    server.analyzeJob.mockResolvedValue({ ...failed, analysis: {} });
    await store().analyzeJob('Another job', resume);
    expect(store()).toMatchObject({ jobAnalysis: null, error: 'Sample outage', analyzing: false });
  });

  it('shows what the LiteLLM update really answered', async () => {
    const alert = vi.spyOn(window, 'alert').mockImplementation(() => {});
    server.updateLiteLLM.mockResolvedValue({ success: true, message: 'No internet connectivity' });
    await store().updateLiteLLM();
    expect(alert).toHaveBeenCalledWith('No internet connectivity');
  });
});
