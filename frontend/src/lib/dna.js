// Small helpers for Orange DNA, kept free of UI imports so they are easy to test.

/** Toggle an id in a list without going over the cap. With a cap of 1 the new pick replaces the old one. */
export const toggleCapped = (list, id, cap) => {
  if (list.includes(id)) return list.filter((x) => x !== id);
  if (list.length >= cap) return cap === 1 ? [id] : list;
  return [...list, id];
};

/** Same rule the server applies to a typed name, so the UI can answer instantly. The server still decides. */
export const looksLikeOrangeName = (value) => /^[A-Za-z]{4,16}$/.test((value || '').trim());
