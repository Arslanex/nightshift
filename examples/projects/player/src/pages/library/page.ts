import { definePage } from '@/shared/page'

export default definePage({
  route: '/',
  template: 'app-shell',
  title: 'Kitaplık',
  slots: {
    main: [{ widget: 'library-grid', defer: 'eager' }],
    side: [{ widget: 'add-download', defer: 'eager' }],
  },
})
