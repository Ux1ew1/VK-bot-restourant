export function status(data: {database?: string}) {
  return data.database === 'ok' ? 'Подключена' : 'Нет связи'
}
