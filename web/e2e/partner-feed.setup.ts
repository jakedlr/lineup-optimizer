import { test as setup } from '@playwright/test'
import { SLEEPER_FEED, sleeperBoard, writeFeed } from './board.ts'

setup('the platforms serve their fixture boards', () => {
  writeFeed()
  writeFeed(SLEEPER_FEED, sleeperBoard)
})
