import { BrowserRouter, Route, Routes } from 'react-router'

import { useServerEvents } from '@/hooks/queries'
import { Layout } from '@/components/Layout'
import { Config } from '@/pages/Config'
import { Feature } from '@/pages/Feature'
import { Mail } from '@/pages/Mail'
import { MyPrs } from '@/pages/MyPrs'
import { Shortcuts } from '@/pages/Shortcuts'
import { Mini } from '@/pages/Mini'
import { NotFound } from '@/pages/NotFound'
import { People } from '@/pages/People'
import { Person } from '@/pages/Person'
import { Reviews } from '@/pages/Reviews'
import { SkillPage } from '@/pages/SkillPage'
import { Usage } from '@/pages/Usage'
import { Home } from '@/pages/Home'
import { WorkspacePage } from '@/pages/WorkspacePage'
import { Workspaces } from '@/pages/Workspaces'

export default function App() {
  useServerEvents()
  return (
    <BrowserRouter>
      <Routes>
        <Route path="mini" element={<Mini />} />
        <Route path="shortcuts" element={<Shortcuts />} />
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="jira/:key" element={<Feature />} />
          <Route path="prs" element={<MyPrs />} />
          <Route path="reviews" element={<Reviews />} />
          <Route path="workspaces" element={<Workspaces />} />
          <Route path="workspaces/:name" element={<WorkspacePage />} />
          <Route path="people" element={<People />} />
          <Route path="people/:key" element={<Person />} />
          <Route path="mail" element={<Mail />} />
          <Route path="usage" element={<Usage />} />
          <Route path="config" element={<Config />} />
          <Route path="p/:name" element={<SkillPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
