import { definePage } from '@/shared/page'

export default definePage({
  route: '/watch/:mediaId',
  template: 'app-shell',
  title: 'İzle',
  slots: {
    main: [{ widget: 'player', defer: 'eager' }],
    side: [{ widget: 'library-grid' }],
  },
})
