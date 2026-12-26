/**
 * Test Suite: the forms above the entry lists
 *
 * "Save" must store what was typed. It used to save the profile without it,
 * and still said that the profile was updated.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import React from 'react';
import { api } from '@/lib/api';
import { useResumeStore } from '@/stores/resumeStore';
import { CertificationsForm } from '@/components/resume/CertificationsForm';
import { EducationForm } from '@/components/resume/EducationForm';
import { ExperienceForm } from '@/components/resume/ExperienceForm';
import { OthersForm } from '@/components/resume/OthersForm';
import { ProjectsForm } from '@/components/resume/ProjectsForm';
import { SkillsForm } from '@/components/resume/SkillsForm';

const toast = vi.hoisted(() => vi.fn());
vi.mock('@/lib/api', () => ({ api: { saveProfile: vi.fn() } }));
vi.mock('@/components/ui/use-toast', () => ({ useToast: () => ({ toast }) }));

const SECTION = 'Awards & Honors';
const saveProfile = vi.mocked(api.saveProfile);
const field = (id: string) => document.getElementById(id) as HTMLInputElement;
const type = (values: Record<string, string>) =>
  Object.entries(values).forEach(([id, value]) => fireEvent.change(field(id), { target: { value } }));
const click = (element: Element) => act(async () => { fireEvent.click(element); });
const save = () => click(screen.getByRole('button', { name: 'Save' }));
const icon = (name: string, row = 0) => click(document.querySelectorAll(`.lucide-${name}`)[row].closest('button')!);
const saved = (key: string) => {
  const list = saveProfile.mock.lastCall![1][key];
  return key === 'others' ? list[SECTION] || [] : list;
};
const job = (company: string, achievements: string[] = []) => ({ company, position: 'Tester', achievements });
const showJobs = (...jobs: ReturnType<typeof job>[]) => {
  act(() => useResumeStore.getState().setResumeData({ ...useResumeStore.getState().resumeData, experience: jobs }));
  render(<ExperienceForm />);
};

beforeEach(() => {
  vi.clearAllMocks();
  Element.prototype.scrollIntoView = vi.fn(); // the test browser has no scrolling
  saveProfile.mockResolvedValue({ success: true });
  useResumeStore.getState().resetResume();
});

describe.each([
  { key: 'education', Form: EducationForm, entry: { institution: 'Sample U', degree: 'BSc' }, required: true },
  { key: 'experience', Form: ExperienceForm, entry: { company: 'Sample Co', position: 'Tester' }, required: true },
  { key: 'skills', Form: SkillsForm, entry: { category: 'Tools', name: 'Excel' }, required: true },
  { key: 'projects', Form: ProjectsForm, entry: { name: 'Bridge', description: 'Built it' }, required: true },
  { key: 'certifications', Form: CertificationsForm, entry: { name: 'PMP', issuer: 'PMI' }, required: true },
  { key: 'others', Form: OthersForm, entry: { title: 'Prize', organization: 'Club' }, required: false },
])('Save in $key', ({ key, Form, entry, required }) => {
  const [first] = Object.keys(entry);

  it('stores a new entry once and empties the form', async () => {
    render(<Form />);
    type(entry);
    await save();
    expect(saved(key)).toEqual([expect.objectContaining(entry)]);
    expect(field(first).value).toBe('');

    await save();
    expect(saved(key)).toHaveLength(1);
  });

  it('stores a change to an existing entry', async () => {
    render(<Form />);
    type(entry);
    await save();
    await icon('pencil');
    expect(field(first).value).toBe(Object.values(entry)[0]);
    type({ [first]: 'Changed' });
    await save();
    expect(saved(key)).toEqual([expect.objectContaining({ ...entry, [first]: 'Changed' })]);
    expect(field(first).value).toBe('');
  });

  it('keeps unfinished text when another tab is opened', async () => {
    const { unmount } = render(<Form />);
    type(entry);
    unmount();
    const again = render(<Form />);
    expect(field(first).value).toBe(Object.values(entry)[0]);
    await save();
    expect(saved(key)).toEqual([expect.objectContaining(entry)]);

    await icon('pencil');
    type({ [first]: 'Changed' });
    again.unmount();
    render(<Form />);
    expect(field(first).value).toBe('Changed');
    await save();
    expect(saved(key)).toEqual([expect.objectContaining({ ...entry, [first]: 'Changed' })]);
  });

  it('forgets unfinished text when another resume is loaded', () => {
    const { unmount } = render(<Form />);
    type(entry);
    unmount();
    act(() => useResumeStore.getState().setResumeData(useResumeStore.getState().resumeData));
    render(<Form />);
    expect(field(first).value).toBe('');
  });

  it('adds nothing when the form is empty', async () => {
    render(<Form />);
    await save();
    expect(saved(key)).toEqual([]);
  });

  it.runIf(required)('says so when a required field is empty, and keeps the text', async () => {
    render(<Form />);
    type({ [first]: 'Only this' });
    await save();
    expect(saveProfile).not.toHaveBeenCalled();
    expect(toast).toHaveBeenLastCalledWith(expect.objectContaining({ title: 'Not saved' }));
    expect(field(first).value).toBe('Only this');
  });
});

describe('Others', () => {
  const others = () => useResumeStore.getState().resumeData.others;

  it('an entry stays in its section when another tab was opened while editing it', async () => {
    act(() => useResumeStore.getState().updateOthers({ Languages: [{ title: 'French' }] }));
    const { unmount } = render(<OthersForm />);
    await icon('pencil');
    type({ title: 'German' });
    unmount();
    render(<OthersForm />);
    await save();
    expect(others()).toEqual({ Languages: [expect.objectContaining({ title: 'German' })] });
  });

  it('"Clear" removes everything', async () => {
    act(() => useResumeStore.getState().updateOthers({ Languages: [{ title: 'French' }] }));
    render(<OthersForm />);
    await click(screen.getByRole('button', { name: 'Clear' }));
    await click(screen.getAllByRole('button', { name: /^Clear/ }).at(-1)!);
    expect(others()).toEqual({});
    expect(screen.queryByText('French')).toBeNull();
  });
});

describe('Achievements', () => {
  it('are saved for an existing job, shown in the list, and need no dash', async () => {
    showJobs(job('Sample Co'));
    await icon('pencil');
    type({ achievements: 'Cut costs by 10%\n- Led a team of 5\n\n-Built a plant\n• Trained staff\n-5% scrap rate' });
    await save();
    const want = ['Cut costs by 10%', 'Led a team of 5', 'Built a plant', 'Trained staff', '-5% scrap rate'];
    expect(saved('experience')).toEqual([expect.objectContaining({ company: 'Sample Co', achievements: want })]);
    expect(screen.getByText('5 achievements')).toBeTruthy();
  });

  it('stay the same when something else is changed', async () => {
    showJobs(job('Sample Co', ['-5% scrap rate', 'Grew - and grew -']));
    await icon('pencil');
    type({ position: 'Lead' });
    await save();
    expect(saved('experience')).toEqual([
      expect.objectContaining({ position: 'Lead', achievements: ['-5% scrap rate', 'Grew - and grew -'] }),
    ]);
  });
});

describe('While an entry is being edited', () => {
  const companies = () => saved('experience').map((entry: any) => entry.company);

  it('deleting another entry does not change which one is saved', async () => {
    showJobs(job('A'), job('B'), job('C'));
    await icon('pencil', 1);
    type({ company: 'B2' });
    await icon('trash2', 0);
    await save();
    expect(companies()).toEqual(['B2', 'C']);
  });

  it('moving it does not change which one is saved', async () => {
    showJobs(job('A'), job('B'), job('C'));
    await icon('pencil', 1);
    type({ company: 'B2' });
    await icon('chevron-up', 1);
    await save();
    expect(companies()).toEqual(['B2', 'A', 'C']);
  });

  it('clearing the list leaves nothing behind', async () => {
    showJobs(job('A'), job('B'));
    await icon('pencil', 1);
    type({ company: 'B2' });
    await click(screen.getByRole('button', { name: 'Clear All' }));
    await save();
    expect(companies()).toEqual([]);
  });
});
