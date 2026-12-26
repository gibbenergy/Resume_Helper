import { useState, type MouseEvent } from 'react';
import { useForm, type DefaultValues, type FieldValues } from 'react-hook-form';
import { useToast } from '@/components/ui/use-toast';
import { useProfileSave } from '@/lib/useProfileSave';

/**
 * The form above a list of entries. It adds a new entry or changes an existing one.
 * "Save" first takes over what was typed, then saves the profile.
 */
export function useEntryForm<Fields extends FieldValues, Entry extends object = Fields>(
  empty: Fields,
  store: (data: Fields, editing: Entry | null) => void
) {
  const { saveProfile } = useProfileSave();
  const { toast } = useToast();
  const { register, handleSubmit, reset, formState: { isDirty } } = useForm<Fields>({
    defaultValues: empty as DefaultValues<Fields>,
  });
  // The entry itself, not its place in the list: that changes when entries are moved or deleted
  const [editing, setEditing] = useState<Entry | null>(null);

  const edit = (entry: Entry, changes: Partial<Fields> = {}) => {
    const values: Record<string, unknown> = { ...entry, ...changes };
    reset(Object.fromEntries(Object.keys(empty).map((field) => [field, values[field] || ''])) as Fields);
    setEditing(entry);
  };

  const close = () => {
    reset(empty);
    setEditing(null);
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
