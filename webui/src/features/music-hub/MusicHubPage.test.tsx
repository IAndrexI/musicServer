import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MusicHubPage } from './MusicHubPage';

describe('MusicHubPage', () => {
  it('renders all 4 hub tabs', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({}),
      }),
    );

    render(<MusicHubPage />);
    expect(screen.getByText('MusicServer Hub')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Integrated Soulseek' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '4-Source Taste Sync' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Jellyfin Paths' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Symfonium & Galaxy Watch' })).toBeInTheDocument();
  });
});
