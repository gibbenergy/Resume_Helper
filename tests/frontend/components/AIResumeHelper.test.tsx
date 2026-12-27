/**
 * Test Suite: AIResumeHelper
 *
 * The message after tailoring tells what the AI left out of the resume.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import React from 'react';
import { api } from '@/lib/api';
import { useAIStore } from '@/stores/aiStore';
import { AIResumeHelper } from '@/components/ai/AIResumeHelper';
import { Toaster } from '@/components/ui/toaster';

vi.mock('@/lib/api', () => ({
  api: new Proxy({} as Record<string, unknown>, {
    get: (methods, name) => (methods[name as string] ??= vi.fn().mockResolvedValue({ success: true })),
  }),
}));

const JOB = 'Sample job';
const RESUME = { personal_info: {}, education: [], experience: [], skills: [], projects: [], certifications: [], others: {} };
const startState = useAIStore.getState();

const tailor = async (putBack: string[]) => {
  let finish: (answer: unknown) => void = () => undefined;
  vi.mocked(api.tailorResume).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  render(<><AIResumeHelper /><Toaster /></>);
  await act(async () => { void useAIStore.getState().tailorResume(RESUME as any, JOB); });
  await act(async () => { finish({ success: true, tailored_resume: { experience: [] }, put_back: putBack }); });
};

describe('AIResumeHelper', () => {
  beforeEach(() => {
    useAIStore.setState({ ...startState, jobAnalysis: { success: true, analysis: { position_title: 'Tester' } } } as any, true);
  });

  it('names what the AI left out', async () => {
    await tailor(['Beta Ltd, Trainee', 'Garden Planner']);
    expect(await screen.findByText(
      'The AI left out: Beta Ltd, Trainee; Garden Planner. The app put it back with your own text.')).toBeInTheDocument();
  });

  it('says nothing special when everything is there', async () => {
    await tailor([]);
    expect(await screen.findByText('Your resume has been tailored successfully.')).toBeInTheDocument();
    expect(screen.queryByText(/left out/)).not.toBeInTheDocument();
  });
});
