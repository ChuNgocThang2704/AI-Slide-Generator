import { useCallback, useState } from 'react';
import { toLocalDateInput } from './adminShared.js';

// The reporting window shared by the revenue and activity pages.
// Starts at the first day of the current month and ends today.
export function useDateRange() {
  const [startDate, setStartDate] = useState(() => {
    const today = new Date();
    return toLocalDateInput(new Date(today.getFullYear(), today.getMonth(), 1));
  });
  const [endDate, setEndDate] = useState(() => toLocalDateInput(new Date()));

  // preset: a number of days (7), 'month' for this month or 'year' for this year.
  // Returns the new range so the caller can reload with it before state has re-rendered.
  const applyPreset = useCallback((preset) => {
    const today = new Date();
    const end = toLocalDateInput(today);
    let start;
    if (preset === 'year') {
      start = `${today.getFullYear()}-01-01`;
    } else if (preset === 'month') {
      start = toLocalDateInput(new Date(today.getFullYear(), today.getMonth(), 1));
    } else {
      const from = new Date(today);
      from.setDate(from.getDate() - (preset - 1));
      start = toLocalDateInput(from);
    }
    setStartDate(start);
    setEndDate(end);
    return { start, end };
  }, []);

  return { startDate, endDate, setStartDate, setEndDate, applyPreset };
}
