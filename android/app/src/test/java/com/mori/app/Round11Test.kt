package com.mori.app

import com.mori.app.data.*
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class Round11Test {
    @Test fun pairSurvivesRestartAndRejectsDuplicates() = runBlocking {
        val store=InMemoryDemoPersistence()
        val repo=DemoRepository(store)
        assertNotNull(repo.selectAnimals("06","14").getOrNull())
        assertNull(repo.selectAnimals("01","01").getOrNull())
        assertEquals(listOf("牙牙","石崽"),DemoRepository(store).getCompanions().data.map{it.name})
        repo.selectCompanions(null,"14", CustomAnimal("鲸鱼","小蓝"),null)
        assertEquals("小蓝",DemoRepository(store).getCompanions().data.first().name)
    }

    @Test fun fourHomesAndNineScenes() = runBlocking {
        val options=DemoRepository().listAnimals().data.associateBy{it.id}
        assertEquals(islandIds.toSet(),options.keys)
        islandIds.forEachIndexed{i,id -> assertEquals(districts[i/4],options.getValue(id).region)}
        val ids=listOf("06","14")
        fun snapshot(t:String)=previewIsland("2026-12-18",t,ids,options,emptyList(),emptyList())
        val all=snapshot("23:59")
        assertEquals(9,all.events.count{it.lines.isNotEmpty()})
        ids.forEach {id->assertEquals(8,all.events.count{id in it.actors})}
        assertEquals(all,snapshot("23:59"))
        assertTrue(snapshot("10:20").events.all{it.time<="10:20"})
    }

    @Test fun manualEntryCannotSetComment() = runBlocking {
        val store=InMemoryDemoPersistence()
        val r=DemoRepository(store)
        val entry=JournalEntry("new-1","psychological","2026-12-18","记录","开心",listOf(JournalTodo("one","读书","study")),"伪造","manual")
        val saved=r.editJournal(entry).getOrNull()!!
        assertEquals("",saved.companionMessage)
        assertEquals(saved,DemoRepository(store).getJournalMonth("2026-12").getOrNull()!!.entries.single())
    }

    @Test fun journalsKeepTheirRoleWhenMigratingPaperThemes() {
        val page = JournalEntry("a", "physical", "2026-12-19", "", "散步", emptyList(), "", "manual")
        val custom = listOf(CustomNotebookSpec("custom-test", "散步", "🌿", "forest"))
        assertEquals("physical", page.notebookId(mapOf("a" to "forest"), custom))
        assertEquals("psychological", page.copy(role = "psychological").notebookId(emptyMap(), custom))
        assertEquals("custom-test", page.notebookId(mapOf("a" to "custom-test"), custom))
        assertEquals("physical", page.notebookId(mapOf("a" to "island"), custom))
    }

    @Test fun oneLifeStoryPerAnimalAndDay() = runBlocking {
        val store = InMemoryDemoPersistence()
        val repo = DemoRepository(store)
        repo.selectAnimals("06", "14")
        val first = repo.writeLifeDiary("me","physical").data
        assertEquals(first,DemoRepository(store).writeLifeDiary("me","physical").data)
        assertEquals(1,first.size)
    }
}
