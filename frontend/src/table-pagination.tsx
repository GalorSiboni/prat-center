import { t } from './i18n';
import { Button, Select } from 'antd';
import { useState } from 'react';
import { formatNumber } from './shared';

const pageSizes = [10, 50, 100] as const;
export type PageSize = typeof pageSizes[number];

export function TablePagination({ page, pageSize, hasNext, loading, onPage, onPageSize }: {
  page: number;
  pageSize: PageSize;
  hasNext: boolean;
  loading: boolean;
  onPage: (page: number) => void;
  onPageSize: (size: PageSize) => void;
}) {
  return <nav className="table-pagination" aria-label={t('pagination.navigation')}>
    <span>{t('pagination.rows_per_page')}</span>
    <Select aria-label={t('pagination.rows_per_page')} value={pageSize} virtual={false}
      options={pageSizes.map(value => ({ value, label: formatNumber(value) }))} onChange={onPageSize} />
    <Button type="text" aria-label={t('pagination.previous')} disabled={page === 1 || loading} onClick={() => onPage(page - 1)}
      icon={<span dir="ltr" aria-hidden="true">&gt;</span>} />
    <span aria-live="polite">{t('pagination.page', { page: formatNumber(page) })}</span>
    <Button type="text" aria-label={t('pagination.next')} disabled={!hasNext || loading} onClick={() => onPage(page + 1)}
      icon={<span dir="ltr" aria-hidden="true">&lt;</span>} />
  </nav>;
}

export function useTablePagination<T>(rows: T[], loading: boolean) {
  const [pageSize, setPageSize] = useState<PageSize>(10);
  const [requestedPage, setPage] = useState(1);
  const page = Math.min(requestedPage, Math.max(1, Math.ceil(rows.length / pageSize)));
  return {
    rows: rows.slice((page - 1) * pageSize, page * pageSize),
    reset: () => setPage(1),
    footer: <TablePagination page={page} pageSize={pageSize} hasNext={page * pageSize < rows.length}
      loading={loading} onPage={setPage} onPageSize={size => { setPageSize(size); setPage(1); }} />,
  };
}
