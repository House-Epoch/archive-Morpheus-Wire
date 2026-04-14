import { env } from './env.mjs';

export function parsePagination(query = {}, defaults = {}) {
  const defaultPage = defaults.defaultPage ?? 1;
  const defaultPageSize = defaults.defaultPageSize ?? env.defaultPageSize;
  const maxPageSize = defaults.maxPageSize ?? env.maxPageSize;
  const page = Math.max(1, Number.parseInt(String(query.page ?? defaultPage), 10) || defaultPage);
  const pageSize = Math.min(
    maxPageSize,
    Math.max(1, Number.parseInt(String(query.pageSize ?? defaultPageSize), 10) || defaultPageSize),
  );
  const from = (page - 1) * pageSize;
  const to = from + pageSize - 1;

  return { page, pageSize, from, to };
}

export function buildPagination(page, pageSize, total) {
  const safeTotal = Math.max(0, total ?? 0);
  const totalPages = safeTotal === 0 ? 1 : Math.ceil(safeTotal / pageSize);

  return {
    page,
    pageSize,
    total: safeTotal,
    totalPages,
    hasNextPage: page < totalPages,
    hasPreviousPage: page > 1,
  };
}

export function buildPageResult(items, page, pageSize, total) {
  return {
    items,
    pagination: buildPagination(page, pageSize, total),
  };
}
