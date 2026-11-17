import { useState, type FormEvent } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { SectionState } from '@/components/TableSection'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { peopleKey, useAction, usePerson } from '@/hooks/queries'
import { api, type Person as PersonRow, type PersonField } from '@/lib/api'

const NONE = 'none'

// A person in people.dir/details.yml, whose details can be edited and saved back to the file
export function Person() {
  const { key = '' } = useParams()
  const data = usePerson(key)
  return (
    <div className="space-y-4">
      <Button variant="ghost" size="sm" className="text-muted-foreground" asChild>
        <Link to="/people">
          <ArrowLeft />
          people
        </Link>
      </Button>
      {data.data ? (
        // keyed by what was loaded, so a save or refetch starts the form afresh
        <PersonForm key={JSON.stringify(data.data.person)} person={data.data.person} fields={data.data.fields} />
      ) : (
        <SectionState loading={data.isPending} error={data.error?.message} />
      )}
    </div>
  )
}

function PersonForm({ person, fields }: { person: PersonRow; fields: PersonField[] }) {
  const initial = Object.fromEntries(fields.map((f) => [f.name, person[f.name] ?? '']))
  const [values, setValues] = useState<Record<string, string>>(initial)
  const save = useAction(api.updatePerson, [peopleKey])
  const changed = Object.fromEntries(Object.entries(values).filter(([name, v]) => v.trim() !== initial[name]))

  const submit = (e: FormEvent) => {
    e.preventDefault()
    save.mutate([person.key, changed])
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{person.name || person.key}</CardTitle>
        <CardDescription className="font-mono text-xs">{person.key}</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            {fields.map((f) => (
              <FieldInput
                key={f.name}
                field={f}
                value={values[f.name] ?? ''}
                onChange={(v) => setValues((prev) => ({ ...prev, [f.name]: v }))}
              />
            ))}
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" disabled={!Object.keys(changed).length} onClick={() => setValues(initial)}>
              reset
            </Button>
            <Button type="submit" disabled={save.isPending || !Object.keys(changed).length}>
              save
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}

function FieldInput({ field, value, onChange }: { field: PersonField; value: string; onChange: (v: string) => void }) {
  const id = `person-${field.name}`
  return (
    <div className="grid gap-2">
      <Label htmlFor={id}>
        {field.name}
        {field.required && <span className="text-muted-foreground">*</span>}
      </Label>
      {field.choices.length ? (
        <Select value={value || NONE} onValueChange={(v) => onChange(v === NONE ? '' : v)}>
          <SelectTrigger id={id} className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {[...(field.required && value ? [] : [NONE]), ...field.choices].map((c) => (
              <SelectItem key={c} value={c}>
                {c}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <Input id={id} value={value} onChange={(e) => onChange(e.target.value)} placeholder={field.description} />
      )}
    </div>
  )
}
