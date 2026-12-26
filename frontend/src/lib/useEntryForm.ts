import { useEffect, type MouseEvent } from 'react';
import { useForm, type DefaultValues, type FieldValues } from 'react-hook-form';
import { useToast } from '@/components/ui/use-toast';
import { useProfileSave } from '@/lib/useProfileSave';
import { useResumeStore } from '@/stores/resumeStore';

/** Like useState, but the value is still there after opening another tab and coming back. */
export function useKeptState<Value>(name: string, initial: Value) {
  const { unfinished, keepUnfinished } = useResumeStore();
  const value = name in unfinished ? (unfinished[name] as Value) : initial;
  return [value, (next: Value) => keepUnfinished(name, next)] as const;
}

/**
 * The form above a list of entries. It adds a new entry or changes an existing one.
 * "Save" first takes over what was typed, then saves the profile.
 * Unfinished text stays when another tab is opened.
 */
export function useEntryForm<Fields extends FieldValues, Entry extends object = Fields>(
  name: string,
  empty: Fields,
  store: (data: Fields, editing: Entry | null) => void
) {
  const { saveProfile } = useProfileSave();
  const { toast } = useToast();
  // The entry itself, not its place in the list: that changes when entries are moved or deleted
  const [edited, setEdited] = useKeptState<{ entry: Entry; values: Fields } | null>(`${name}-edited`, null);
  const editing = edited?.entry ?? null;
  const { register, handleSubmit, reset, getValues, formState: { isDirty } } = useForm<Fields>({
    defaultValues: (edited?.values ?? empty) as DefaultValues<Fields>,
  });

  useEffect(() => {
    const { unfinished, keepUnfinished } = useResumeStore.getState();
    if (unfinished[name]) reset(unfinished[name] as Fields, { keepDefaultValues: true });
    return () => keepUnfinished(name, getValues());
  }, [name, reset, getValues]);

  const edit = (entry: Entry, changes: Partial<Fields> = {}) => {
    const all: Record<string, unknown> = { ...entry, ...changes };
    const values = Object.fromEntries(Object.keys(empty).map((field) => [field, all[field] || ''])) as Fields;
    reset(values);
    setEdited({ entry, values });
  };

  const close = () => {
    reset(empty);
    setEdited(null);
  };

  const storeEntry = (data: Fields) => {
    store(data, editing);
    close();
  };

  const save = async (event: MouseEvent<HTMLButtonElement>, changed = isDirty) => {
    if (changed) {
      if (!event.currentTarget.form?.reportValidity()) return;
      let stored = false;
      await handleSubmit((data) => {
        storeEntry(data);
        stored = true;
      })();
      if (!stored) {
        toast({
          title: 'Not saved',
          description: 'Fill in the fields marked with *, then save again.',
          variant: 'destructive',
        });
        return;
      }
    } else {
      close();
    }
    await saveProfile();
  };

  return { register, submit: handleSubmit(storeEntry), save, edit, close, editing, isDirty };
}
