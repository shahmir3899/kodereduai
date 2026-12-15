import { useCallback, useRef } from 'react';
import { useFocusEffect } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';

// Tab screens stay mounted, so coming back to one never reloads its lists by itself: "Announce results"
// stayed off after the marks were entered on another screen, on the web or by another teacher (2026-12-15).
// The first focus is skipped (the queries load then anyway), and a reload already running is not restarted.
export function useRefreshOnFocus(root: string): void {
  const qc = useQueryClient();
  const opened = useRef(false);
  useFocusEffect(useCallback(() => {
    if (!opened.current) { opened.current = true; return; }
    void qc.refetchQueries({ predicate: (q) => q.queryKey[0] === root, type: 'active' }, { cancelRefetch: false });
  }, [qc, root]));
}
