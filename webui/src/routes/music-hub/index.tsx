import { createFileRoute } from '@tanstack/react-router';
import { MusicHubPage } from '../../features/music-hub/MusicHubPage';

export const Route = createFileRoute('/music-hub/')({
  component: MusicHubPage,
});
