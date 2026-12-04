export function pdfHref(id, page) {
  const fragment = Number.isSafeInteger(page) && page > 0 ? '#page=' + page : '';
  return '/api/documents/' + encodeURIComponent(id) + '/file' + fragment;
}

export function messageReferences(message) {
  if (message.citations?.length) return { title: 'Sources', items: message.citations };
  return { title: 'Closest passages', items: message.closestPassages ?? [] };
}

