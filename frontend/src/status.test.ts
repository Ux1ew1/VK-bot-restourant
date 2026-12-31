import {expect, test} from 'vitest'
import {status} from './status'

test('database state', () => {
  expect(status({database:'ok'})).toBe('Подключена')
  expect(status({})).toBe('Нет связи')
})
