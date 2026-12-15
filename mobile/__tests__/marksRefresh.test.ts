import { QueryClient, QueryObserver } from '@tanstack/react-query';

jest.mock('../services/api', () => ({ examinationsApi: {} }));
jest.mock('../hooks/useScopedQuery', () => ({}));
jest.mock('../hooks/useAcademicYear', () => ({}));

import { refreshAfterMarks } from '../hooks/useExamGroups';

// The Exams screen stays mounted behind Marks Entry, so its list has an observer the whole time.
async function openList(root: string) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, gcTime: Infinity } } });
  const load = jest.fn(async () => []);
  const key = [root, 1, 5];
  const close = new QueryObserver(client, { queryKey: key, queryFn: load }).subscribe(() => {});
  await new Promise((r) => setTimeout(r, 0));
  expect(load).toHaveBeenCalledTimes(1);
  return { client, load, key, close };
}

describe('refreshAfterMarks', () => {
  it.each(['examGroups', 'examsAdmin', 'examResults'])('reloads the open %s list after marks are saved', async (root) => {
    const { client, load, close } = await openList(root);
    refreshAfterMarks(client);
    await new Promise((r) => setTimeout(r, 0));
    expect(load).toHaveBeenCalledTimes(2);
    close();
  });

  it('only marks the lists old between students', async () => {
    const { client, load, key, close } = await openList('examGroups');
    refreshAfterMarks(client, true);
    await new Promise((r) => setTimeout(r, 0));
    expect(load).toHaveBeenCalledTimes(1);
    expect(client.getQueryState(key)?.isInvalidated).toBe(true);
    close();
  });
});
