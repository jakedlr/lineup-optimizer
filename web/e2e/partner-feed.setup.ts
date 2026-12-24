import { test as setup } from '@playwright/test'
import { SLEEPER_FEED, sleeperBoard, UNDERDOG_FEED, underdogBoard, writeFeed } from './board.ts'

setup('the platforms serve their fixture boards', () => {
  writeFeed()
  writeFeed(SLEEPER_FEED, sleeperBoard)
  writeFeed(UNDERDOG_FEED, underdogBoard)
})
