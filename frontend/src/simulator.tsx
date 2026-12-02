import { t } from './i18n';
import { useEffect, useState } from 'react';
import { Alert, Button, Card, Form, Input, Select, Space, Spin, Typography } from 'antd';
import { api, ApiError, errorText } from './api';
import { answerText, formatDate, InactiveEvent, NoResults, Reference, ReferenceMessage, StatusTag, type Answer, type RequestSummary } from './shared';

type Identity = { id: number; name: string; phone: string };
import type { Field } from './form-fields';
type State = {
  revision: number;
  confirmed_reference?: string;
} & (
  | { step: 'identify' | 'menu' }
  | { step: 'events'; events: { id: number; name: string }[] }
  | { step: 'free_text'; attempt_id: string }
  | { step: 'answer'; field: Field; answers: Answer[] }
  | { step: 'summary'; answers: Answer[]; attempt_id: string }
  | { step: 'done'; reference: string }
  | { step: 'unavailable' }
  | { step: 'lookup'; requests: RequestSummary[] }
);
type Session = { link_id?: number; csrf?: string; state: State };

export function Simulator({ guest = false }: { guest?: boolean }) {
  const [identities, setIdentities] = useState<Identity[] | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [input, setInput] = useState('');

  async function resume() {
    try {
      setSession(guest ? { state: await api<State>('/chat/conversation') }
        : await api<Session>('/simulator/conversation'));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setSession(null);
      else throw failure;
    }
  }
  async function initialize() {
    setLoading(true);
    setError('');
    try {
      if (!guest) setIdentities(await api<Identity[]>('/simulator/identities'));
      await resume();
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 404
        ? t('chat.disabled') : errorText(failure));
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { void initialize(); }, []);

  async function select(link_id: number) {
    setBusy(true);
    setError('');
    setInput('');
    try {
      await api('/simulator/session', { method: 'POST', body: { link_id } });
      await resume();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function identify(values: { first_name: string; last_name: string; phone: string; personal_number: string }) {
    setBusy(true);
    setError('');
    try {
      setSession({ state: await api<State>('/chat/identity', { method: 'POST', body: values }) });
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }

  async function send(action: string, value?: string | number | boolean | null, message?: string) {
    if (!session || busy) return;
    setBusy(true);
    setError('');
    try {
      const state = await api<State>(guest ? '/chat/actions' : '/simulator/actions', {
        method: 'POST', csrf: session.csrf, body: { action, value, message, revision: session.state.revision },
      });
      setSession({ ...session, state });
      setInput('');
    } catch (failure) {
      if (failure instanceof ApiError &&
          (failure.status === 401 || failure.code === 'errors.conversation_changed')) {
        try { await resume(); } catch (resumeError) { setError(errorText(resumeError)); return; }
      }
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  const state = session?.state;
  function textInput(label: string, action: string, ltr = false, limit = 200, multiline = false) {
    return <Form onFinish={() => send(action, input)} className="chat-input">
      {multiline ? <Input.TextArea aria-label={label} placeholder={label} value={input}
        onChange={event => setInput(event.target.value)} maxLength={limit} disabled={busy} /> :
        <Input aria-label={label} placeholder={label} value={input} dir={ltr ? 'ltr' : 'rtl'}
          onChange={event => setInput(event.target.value)} maxLength={limit} disabled={busy} />}
      <Button type="primary" htmlType="submit" disabled={!input.trim()} loading={busy}>{t('common.send')}</Button>
    </Form>;
  }

  return <div className="chat-page">
    <div className="screen-heading"><Typography.Title level={1}>{t(guest ? 'chat.web_title' : 'chat.title')}</Typography.Title></div>
    <Card className="chat-card" title={t(guest ? 'chat.web_conversation' : 'chat.test_conversation')} extra={state && state.step !== 'menu' && state.step !== 'identify' &&
      <Button type="link" disabled={busy} onClick={() => send('menu')}>{t('chat.back_to_menu')}</Button>}>
      {loading && <Spin aria-label={t('chat.loading')} />}
      {error && <Alert type="error" showIcon message={error} className="notice"
        action={!identities && <Button onClick={initialize}>{t('common.retry')}</Button>} />}
      {identities && <div className="identity-picker">
        <label htmlFor="test-phone">{t('chat.test_phone')}</label>
        <Select virtual={false} id="test-phone" aria-label={t('chat.test_phone')} value={session?.link_id} onChange={select} disabled={busy}
          placeholder={t('chat.choose_test_phone')} notFoundContent={t('chat.no_test_phones')}
          options={identities.map(({ id, phone, name }) => ({
            value: id, label: <>{name} · <bdi dir="ltr">{phone}</bdi></>,
          }))} />
      </div>}
      {state && <div className="chat-content" aria-live="polite">
        {state.confirmed_reference && state.step !== 'done' &&
          <Alert type="success" message={<ReferenceMessage message="chat.created" reference={state.confirmed_reference} />} />}
        {(state.step === 'answer' || state.step === 'summary') && state.answers.map((answer, index) =>
          <div className="chat-exchange" key={index}>
            <div className="bubble">{answer.label}</div>
            <div className="bubble outgoing">{answerText(answer)}</div>
          </div>)}
        {state.step === 'identify' && <Form layout="vertical" className="full-width" onFinish={identify}>
          <div className="bubble">{t('chat.identify')}</div>
          {(['first_name', 'last_name', 'phone', 'personal_number'] as const).map(field => {
            const numeric = field === 'phone' || field === 'personal_number';
            return <Form.Item key={field} label={t('chat.' + field)} name={field}
              rules={[{ required: true, whitespace: true, message: t('errors.invalid_input') }]}>
              <Input dir={numeric ? 'ltr' : undefined} inputMode={numeric ? 'tel' : undefined}
                autoComplete={{ first_name: 'given-name', last_name: 'family-name', phone: 'tel', personal_number: 'off' }[field]}
                maxLength={numeric ? 20 : 60} />
            </Form.Item>;
          })}
          <Button type="primary" htmlType="submit" loading={busy}>{t('chat.continue')}</Button>
        </Form>}
        {state.step === 'menu' && <>
          <div className="bubble">{t('chat.greeting')}</div>
          <Space wrap>
            <Button type="primary" disabled={busy} onClick={() => send('start')}>{t('chat.new_request')}</Button>
            <Button disabled={busy} onClick={() => send('lookup')}>{t('chat.existing_request')}</Button>
          </Space>
        </>}
        {state.step === 'events' && <>
          <div className="bubble">{t('chat.choose_event')}</div>
          {state.events.length ? <Space wrap>{state.events.map(event =>
            <Button key={event.id} disabled={busy} onClick={() => send('select', event.id)}>{event.name}</Button>
          )}</Space> : <NoResults text={t('chat.no_events')} />}
        </>}
        {state.step === 'free_text' && <>
          <div className="bubble">{t('chat.describe_request')}</div>
          <Form className="full-width" onFinish={() => send('submit', state.attempt_id, input)}>
            <Input.TextArea aria-label={t('chat.request_content')} placeholder={t('chat.request_placeholder')} rows={4}
              value={input} onChange={event => setInput(event.target.value)} maxLength={2000}
              showCount disabled={busy} />
            <Button className="chat-send" type="primary" htmlType="submit"
              disabled={!input.trim()} loading={busy}>{t('chat.send_request')}</Button>
          </Form>
        </>}
        {state.step === 'answer' && <>
          <div className="bubble">{state.field.label}</div>
          {state.field.kind === 'boolean' ? <Space wrap>
            <Button disabled={busy} onClick={() => send('answer', true)}>{t('common.yes')}</Button>
            <Button disabled={busy} onClick={() => send('answer', false)}>{t('common.no')}</Button>
          </Space> : state.field.kind !== 'select' ?
            textInput(state.field.kind === 'date' ? t('chat.date_format') : t('chat.answer_placeholder'), 'answer',
              ['date', 'number'].includes(state.field.kind), state.field.kind === 'long_text' ? 2000 : 200,
              state.field.kind === 'long_text') : <Space wrap>
            {state.field.choices.map(choice =>
              <Button key={choice.id} disabled={busy} onClick={() => send('answer', choice.id)}>{choice.label}</Button>
            )}
          </Space>}
          {!state.field.required && <Button disabled={busy} onClick={() => send('answer', null)}>{t('chat.skip')}</Button>}
        </>}
        {state.step === 'summary' && <>
          <div className="bubble">{t('chat.review_answers')}</div>
          <Button type="primary" loading={busy} onClick={() => send('confirm', state.attempt_id)}>{t('chat.confirm')}</Button>
        </>}
        {state.step === 'unavailable' && <div className="bubble">{t('chat.unavailable')}</div>}
        {state.step === 'done' && <div className="bubble">
          <ReferenceMessage message="chat.created" reference={state.reference} />
        </div>}
        {state.step === 'lookup' && <>
          <div className="bubble">{t(guest ? 'chat.guest_lookup' : 'chat.lookup_prompt')}</div>
          {!guest && textInput(t('requests.reference'), 'reference', true)}
          {state.requests.length ? state.requests.map(item => <div className="bubble" key={item.reference}>
            <Space wrap><Reference value={item.reference} /><span>{item.event_type}</span><InactiveEvent active={item.event_active} /><StatusTag status={item.status} /></Space>
            <div className="secondary">{t('chat.updated_at', { date: formatDate(item.updated_at) })}</div>
          </div>) : <NoResults text={t('requests.empty')} />}
        </>}
      </div>}
    </Card>
  </div>;
}
