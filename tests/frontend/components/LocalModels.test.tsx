/**
 * Test Suite: LocalModels
 *
 * Pick a local AI model: download, progress, use and delete.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import React from 'react';
import { api } from '@/lib/api';
import { useAIStore } from '@/stores/aiStore';
import { LocalModels } from '@/components/ai/LocalModels';

vi.mock('@/lib/api', () => ({
  api: {
    getLocalModels: vi.fn(),
    getLocalDownload: vi.fn(),
    startLocalDownload: vi.fn(),
    cancelLocalDownload: vi.fn(),
    deleteLocalModel: vi.fn(),
    getModels: vi.fn(),
    saveAISettings: vi.fn(),
  },
}));

const server = vi.mocked(api);
const startState = useAIStore.getState();
const NAME = 'ggml-org/Small-GGUF:Q4_K_M';
const ID = `openai/${NAME}`;
const list = (downloaded: boolean) => ({
  success: true, supported: true, program: 'llama.cpp', can_cancel: true, can_delete: true, memory_gb: 16, models: [{ id: ID, name: NAME, size: 3e9, downloaded }],
});
const state = (step: string, changes = {}) => ({ success: true, step, model: NAME, done: 0, total: 0, error: null, ...changes });
const wait = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const show = async (provider = 'llama.cpp') => { render(<LocalModels provider={provider} />); await wait(); };

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  useAIStore.setState({ ...startState, provider: 'llama.cpp' }, true);
  server.getLocalModels.mockResolvedValue(list(false));
  server.getLocalDownload.mockResolvedValue(state('idle', { model: null }));
  server.getModels.mockResolvedValue({ success: true, models: [ID], default: ID });
  server.saveAISettings.mockResolvedValue({ success: true, has_key: true });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('LocalModels', () => {
  it('downloads a model, shows the progress and then uses the model', async () => {
    await show();
    expect(screen.getByText('3.0 GB')).toBeInTheDocument();
    server.startLocalDownload.mockResolvedValue(state('program'));
    fireEvent.click(screen.getByRole('button', { name: 'Download' }));
    await wait();
    expect(server.startLocalDownload).toHaveBeenCalledWith('llama.cpp', NAME);
    expect(screen.getByRole('button', { name: 'Download' })).toBeDisabled();

    server.getLocalDownload.mockResolvedValue(state('model', { done: 0.75e9, total: 3e9 }));
    await wait(1000);
    expect(screen.getByText('Downloading Small: 0.8 GB of 3.0 GB (25%)')).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '25');

    server.getLocalDownload.mockResolvedValue(state('done'));
    server.getLocalModels.mockResolvedValue(list(true));
    await wait(1000);
    expect(server.saveAISettings).toHaveBeenCalledWith('llama.cpp', ID);
    expect(screen.getByText('In use')).toBeInTheDocument();
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
  });

  it('shows a download that is already running, and can cancel it', async () => {
    server.getLocalDownload.mockResolvedValue(state('model', { done: 1e9, total: 3e9 }));
    await show();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(server.cancelLocalDownload).toHaveBeenCalledWith('llama.cpp');
    server.getLocalDownload.mockResolvedValue(state('cancelled'));
    await wait(1000);
    expect(screen.getByRole('button', { name: 'Download' })).toBeEnabled();
    expect(server.saveAISettings).not.toHaveBeenCalled();
  });

  it('shows why a download failed', async () => {
    await show();
    server.startLocalDownload.mockResolvedValue(state('program'));
    server.getLocalDownload.mockResolvedValue(state('failed', { error: 'The download stopped.' }));
    fireEvent.click(screen.getByRole('button', { name: 'Download' }));
    await wait();
    await wait(1000);
    expect(screen.getByRole('alert')).toHaveTextContent('The download stopped.');
    expect(screen.getByRole('button', { name: 'Download' })).toBeEnabled();
  });

  it('can use and delete a downloaded model', async () => {
    server.getLocalModels.mockResolvedValue(list(true));
    await show();
    fireEvent.click(screen.getByRole('button', { name: 'Use' }));
    await wait();
    expect(server.saveAISettings).toHaveBeenCalledWith('llama.cpp', ID);

    server.getLocalModels.mockResolvedValue(list(false));
    server.getModels.mockResolvedValue({ success: true, models: [], default: null });
    fireEvent.click(screen.getByRole('button', { name: 'Delete Small' }));
    await wait();
    expect(server.deleteLocalModel).toHaveBeenCalledWith('llama.cpp', NAME);
    expect(screen.getByRole('button', { name: 'Download' })).toBeInTheDocument();
    expect(useAIStore.getState().model).toBeNull();
  });

  it('explains when the list cannot be loaded, and can try again', async () => {
    server.getLocalModels.mockRejectedValueOnce(new Error('Check your internet connection.'));
    await show();
    expect(screen.getByRole('alert')).toHaveTextContent('Check your internet connection.');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await wait();
    expect(screen.getByRole('button', { name: 'Download' })).toBeInTheDocument();
  });

  it('works with a program that uses its own names and cannot cancel or delete', async () => {
    const box = 'openai/small';
    const lmStudio = (downloaded: boolean) => ({
      ...list(downloaded), program: 'LM Studio', can_cancel: false, can_delete: false,
      models: [{ id: downloaded ? box : ID, name: NAME, size: 3e9, downloaded }],
    });
    useAIStore.setState({ provider: 'LM Studio' });
    server.getLocalModels.mockResolvedValue(lmStudio(false));
    server.getModels.mockResolvedValue({ success: true, models: [box], default: box });
    await show('LM Studio');
    expect(server.getLocalModels).toHaveBeenCalledWith('LM Studio');
    expect(screen.getByText(/LM Studio gets the model from Hugging Face/)).toBeInTheDocument();

    server.startLocalDownload.mockResolvedValue(state('model', { done: 1e9, total: 3e9 }));
    server.getLocalDownload.mockResolvedValue(state('model', { done: 1e9, total: 3e9 }));
    fireEvent.click(screen.getByRole('button', { name: 'Download' }));
    await wait();
    expect(server.startLocalDownload).toHaveBeenCalledWith('LM Studio', NAME);
    expect(screen.getByText('To stop it, open LM Studio')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument();

    server.getLocalDownload.mockResolvedValue(state('done'));
    server.getLocalModels.mockResolvedValue(lmStudio(true));
    await wait(1000);
    expect(server.saveAISettings).toHaveBeenCalledWith('LM Studio', box);
    expect(screen.getByText('In use')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete Small' })).not.toBeInTheDocument();
  });

  it('shows nothing where downloads are not supported', async () => {
    server.getLocalModels.mockResolvedValue({ success: true, supported: false, models: [] });
    const { container } = render(<LocalModels provider="llama.cpp" />);
    await wait();
    expect(container).toBeEmptyDOMElement();
  });
});
