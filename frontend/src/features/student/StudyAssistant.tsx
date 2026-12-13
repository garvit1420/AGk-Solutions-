import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { ErrorAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api'
import type { AssistantHistory } from '@/types/college'

const STARTERS = [
  'Make a 7-day study plan for my weakest subjects',
  'How should I clear my backlogs?',
  'Break down my semester performance',
  'What should I revise first?',
]
const KEY = ['study-assistant']

export function StudyAssistant() {
  const client = useQueryClient()
  const [draft, setDraft] = useState('')
  const thread = useRef<HTMLDivElement>(null)
  const history = useQuery({
    queryKey: KEY,
    queryFn: ({ signal }) => apiFetch<AssistantHistory>('/me/assistant/messages/', { signal }),
  })
  const send = useMutation({
    mutationFn: (message: string) =>
      apiFetch('/me/assistant/chat/', { method: 'POST', body: { message } }),
    onSuccess: () => setDraft(''),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  })
  const clear = useMutation({
    mutationFn: () => apiFetch('/me/assistant/messages/', { method: 'DELETE' }),
    onSuccess: () => send.reset(),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  })

  const data = history.data
  const messages = data?.results ?? []
  const pending = send.isPending ? send.variables : null
  const blocked = !data || data.remaining === 0 || send.isPending || clear.isPending

  useEffect(() => {
    const box = thread.current
    if (box) box.scrollTop = box.scrollHeight
  }, [messages.length, pending])

  function ask(text: string) {
    const message = text.trim()
    if (message && !blocked) send.mutate(message)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    ask(draft)
  }

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <CardTitle>AI Study Assistant</CardTitle>
        {data && (
          <span className="text-xs text-muted-foreground tabular-nums">
            {data.remaining} of {data.limit} messages left today
          </span>
        )}
      </CardHeader>
      <CardContent className="grid gap-3">
        <p className="text-xs text-muted-foreground">
          AI study assistant — based on your published results and released feedback. Check important
          advice with your teacher.
          {data && !data.ai_active && ' Full chat is off, so you will get a rule-based summary.'}
        </p>
        <ErrorAlert error={history.error} fallback="Could not load the study assistant." />
        {history.isPending && <Skeleton className="h-32 rounded-lg" />}

        {(messages.length > 0 || pending) && (
          <div ref={thread} role="log" aria-label="Conversation" className="max-h-[28rem] overflow-y-auto">
            <ul className="grid gap-2">
              {messages.map((m) => (
                <Bubble key={m.id} mine={m.role === 'user'} text={m.content} />
              ))}
              {pending && <Bubble mine text={pending} />}
              {pending && <li className="text-sm text-muted-foreground">Thinking…</li>}
            </ul>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {STARTERS.map((prompt) => (
            <Button
              key={prompt}
              type="button"
              variant="outline"
              size="sm"
              className="h-auto max-w-full py-1.5 text-left whitespace-normal"
              disabled={blocked}
              onClick={() => ask(prompt)}
            >
              {prompt}
            </Button>
          ))}
        </div>

        <ErrorAlert error={send.error} fallback="Could not send your message." />
        <ErrorAlert error={clear.error} fallback="Could not clear the chat." />
        {data?.remaining === 0 && (
          <p className="text-sm text-muted-foreground">You have used today’s messages. Come back tomorrow.</p>
        )}

        <form onSubmit={submit} className="flex gap-2">
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            maxLength={1000}
            aria-label="Your question"
            placeholder="Ask about your studies"
            disabled={!data || data.remaining === 0}
          />
          <Button type="submit" disabled={blocked || !draft.trim()}>
            Send
          </Button>
        </form>

        {messages.length > 0 && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="justify-self-start"
            disabled={clear.isPending || send.isPending}
            onClick={() => clear.mutate()}
          >
            Clear chat
          </Button>
        )}
      </CardContent>
    </Card>
  )
}

function Bubble({ mine, text }: { mine: boolean; text: string }) {
  return (
    <li
      className={`max-w-[85%] rounded-lg px-3 py-2 text-sm break-words whitespace-pre-wrap ${
        mine ? 'justify-self-end bg-accent' : 'justify-self-start bg-muted'
      }`}
    >
      <span className="sr-only">{mine ? 'You: ' : 'Assistant: '}</span>
      {text}
    </li>
  )
}
