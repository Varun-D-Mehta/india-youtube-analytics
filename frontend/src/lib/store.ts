import { create } from 'zustand';

export interface FilterState {
  tier: number | undefined;
  brandId: number | undefined;
  topicId: number | undefined;
  languageId: number | undefined;
  search: string;

  setTier: (tier: number | undefined) => void;
  setBrandId: (id: number | undefined) => void;
  setTopicId: (id: number | undefined) => void;
  setLanguageId: (id: number | undefined) => void;
  setSearch: (s: string) => void;
  reset: () => void;
}

export const useFilterStore = create<FilterState>((set) => ({
  tier: undefined,
  brandId: undefined,
  topicId: undefined,
  languageId: undefined,
  search: '',

  setTier: (tier) => set({ tier }),
  setBrandId: (brandId) => set({ brandId }),
  setTopicId: (topicId) => set({ topicId }),
  setLanguageId: (languageId) => set({ languageId }),
  setSearch: (search) => set({ search }),
  reset: () =>
    set({
      tier: undefined,
      brandId: undefined,
      topicId: undefined,
      languageId: undefined,
      search: '',
    }),
}));
